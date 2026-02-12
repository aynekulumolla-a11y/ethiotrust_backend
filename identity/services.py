from django.db import transaction
from django.utils import timezone
from django.core.cache import cache
from datetime import timedelta
from core import constants as C
from .models import NGO, NGOStaff, User, Permission, UserPermission,NGOBlacklist, GlobalFaydaBlacklist
from django.db import transaction
from .utils import (
    log_identity_audit, 
    set_cached_verification_status, 
    check_fayda_circuit_breaker
)

class IdentityVerificationService:
    """
    SRS Section 3.4.2.1: Unified Identity Verification.
    Handles Progressive KYC (Level 1 -> Level 2) and Fayda API Integration.
    """
    @staticmethod
    def check_donation_eligibility(user, amount):
        if amount > C.LIMITS['L1_MAX_DONATION_ETB']:
            if user.trust_level < C.TRUST_LEVELS['VERIFIED']:
                return False, f"Donations above {C.LIMITS['L1_MAX_DONATION_ETB']} ETB require Fayda ID."
        return True, "Eligible"

    @staticmethod
    def can_create_campaign(user):
        if user.trust_level < C.TRUST_LEVELS['VERIFIED']:
            return False, "Campaign creation requires Level 2 verification."
        return True, "Allowed"

    @staticmethod
    @transaction.atomic
    def upgrade_to_level_2(user, fayda_id_data):
        """
        Circuit Breaker Protected Fayda Verification.
        Updates user to verified status and synchronizes Legal Name.
        """
        if not check_fayda_circuit_breaker():
            log_identity_audit(user, "VERIFICATION_FAILED", "Fayda API Circuit OPEN.")
            return None, "Identity service is currently throttled."

        # Legal Name Consistency Check
        if not IdentityVerificationService._is_name_compatible(user.full_name, fayda_id_data['full_name']):
             return None, "Account name mismatch with Fayda legal records."

        try:
            user.fayda_status = True
            user.trust_level = C.TRUST_LEVELS['VERIFIED']
            # UPDATE: Sync official legal name for financial compliance
            user.full_name = fayda_id_data['full_name'] 
            user.save(update_fields=['fayda_status', 'trust_level', 'full_name'])

            set_cached_verification_status(user.user_id, "VERIFIED")
            cache.delete("fayda_failure_count")

            log_identity_audit(user, "TRUST_UPGRADE", f"Verified via Fayda. Legal Name Synced: {user.full_name}")
            return user, "Success"

        except Exception as e:
            fail_count = cache.get("fayda_failure_count", 0) + 1
            cache.set("fayda_failure_count", fail_count, timeout=C.RESILIENCE['RETRY_DELAY_SEC'])
            return None, str(e)

    @staticmethod
    def _is_name_compatible(current_name, legal_name):
        return legal_name.lower().startswith(current_name.lower()[:3])

class SocialAuthService:
    """Handles Chapter 2.1: Password-less Social Authentication with Conflict Resolution."""
    @staticmethod
    @transaction.atomic
    def register_or_login_social(profile_data):
        social_id = profile_data.get('social_id')
        provider = profile_data.get('auth_provider')
        email = profile_data.get('email')
        
        # 1. Check if user already exists with this social ID
        user = User.objects.filter(social_id=social_id, auth_provider=provider).first()
        
        if not user:
            # 2. CONFLICT CHECK: Check if email is already taken by a local account
            if email and User.objects.filter(email=email).exists():
                # Link social ID to existing email account to prevent duplicates
                user = User.objects.get(email=email)
                user.social_id = social_id
                user.auth_provider = provider
                user.save(update_fields=['social_id', 'auth_provider'])
                log_identity_audit(user, "SOCIAL_LINKING", f"Linked {provider} to existing email account.")
            else:
                # 3. CREATE NEW: Fresh social registration
                user = User.objects.create(
                    full_name=profile_data.get('full_name'),
                    email=email,
                    social_id=social_id,
                    auth_provider=provider,
                    trust_level=C.TRUST_LEVELS['BASIC'],
                    is_staff=False # Safety lock
                )
                user.set_unusable_password() 
                user.save()
                log_identity_audit(user, "SOCIAL_REGISTRATION", f"User joined via {provider}.")
        
        return user

class ProfileService:
    """Handles User-driven security settings with Staff Policy Enforcement."""
    @staticmethod
    @transaction.atomic
    def toggle_mfa(user, enable=True):
        if not enable and user.is_staff:
            return False, "Security Policy: NGO Staff accounts must maintain MFA enabled."
        
        user.mfa_enabled = enable
        user.save(update_fields=['mfa_enabled'])
        log_identity_audit(user, "MFA_SETTING_CHANGED", f"MFA {'enabled' if enable else 'disabled'}")
        return True, "Success"
class NGOService:
    """
    SRS Section 3.4.2.2: Institutional Onboarding & Governance Service.
    Handles the end-to-end lifecycle of activating an NGO on the EthioTrust platform.
    """

    @staticmethod
    @transaction.atomic
    def onboard_ngo(onboarded_by, ngo_data):
        """
        Finalizes the onboarding process for a new NGO.
        
        Business Logic Implemented:
        - Decouples Many-to-Many and Foreign Key relationships for safe creation.
        - Automatically assigns the Super-Admin who approved the registration.
        - Enforces 'is_staff' status and MFA for the Head Admin (SRS 5.1.1).
        - Links the User identity to the NGO entity for Multi-Tenant Isolation.
        """
        
        # 1. Extract Many-to-Many fields (Sectors) and the Admin User object
        # This prevents errors during the NGO.objects.create() call
        admin_user = ngo_data.pop('admin_user')
        supported_sectors = ngo_data.pop('supported_sectors', [])
        
        # 2. Add System-Generated Metadata (Section 3.4.2.2)
        # Record who onboarded the NGO and when it was activated
        ngo_data['activated_at'] = timezone.now()
        ngo_data['onboarded_by'] = onboarded_by
        ngo_data['admin_user'] = admin_user
        
        # 3. Create the NGO Instance
        ngo = NGO.objects.create(**ngo_data)
        
        # 4. Link Campaign Categories (Sectors)
        # Assign the sectors the NGO is legally authorized to support
        if supported_sectors:
            ngo.supported_sectors.set(supported_sectors)

        # 5. ELEVATE ADMIN USER STATUS (Security Enforcement)
        # Per Section 5.1.1: Head Admins must have staff access and MFA enabled.
        # This logic ensures the admin_user is properly linked to the NGO tenant.
        admin_user.ngo = ngo           # Multi-tenant linkage
        admin_user.is_staff = True     # Dashboard access
        admin_user.mfa_enabled = True  # Mandatory MFA for high-privilege NGO roles
        
        # Save updated user profile fields
        admin_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 6. AUDIT TRAIL (Section 5.1.2-A)
        # Maintain an immutable record of the onboarding for ACSO compliance
        log_identity_audit(
            onboarded_by, 
            "NGO_ONBOARDING", 
            f"Institutional activation complete for '{ngo.ngo_name}'. "
            f"Assigned Admin: {admin_user.full_name} (ID: {admin_user.user_id})"
        )
        
        return ngo

class StaffService:
    """
    SRS Section 3.4.2.3: NGO Workforce Management.
    Handles staff recruitment, role assignment, and access revocation.
    """

    @staticmethod
    @transaction.atomic
    def add_staff(admin_user, target_user, role):
        """
        Recruits a user to an NGO.
        - Enforces Multi-tenant isolation (Links user to admin's NGO).
        - Elevates user status to is_staff.
        - Enforces Mandatory MFA (Section 5.1.1).
        """
        # 1. Verification Logic: Ensure target is not already staff elsewhere
        if target_user.ngo and target_user.ngo != admin_user.ngo:
            return None, "User is already affiliated with another NGO."

        # 2. Update User Identity status
        target_user.ngo = admin_user.ngo
        target_user.is_staff = True
        target_user.mfa_enabled = True  # NFR-2.4.1.2: Mandatory for NGO staff
        target_user.save()

        # 3. Determine granular permission based on role
        # Rule: Only Reviewers get 'can_approve' by default
        can_approve = (role == C.ROLES['REVIEWER'])

        # 4. Create the NGOStaff linkage record
        staff = NGOStaff.objects.create(
            ngo=admin_user.ngo,
            user=target_user,
            staff_role=role,
            can_approve=can_approve,
            onboarded_by=admin_user
        )

        log_identity_audit(
            admin_user, 
            "STAFF_RECRUITMENT", 
            f"Role {role} assigned to {target_user.full_name} for NGO {admin_user.ngo.ngo_name}"
        )
        return staff, "Staff successfully added."

    @staticmethod
    @transaction.atomic
    def update_staff_status(admin_user, staff_instance, is_active):
        """
        UC-02: Handles deactivation of staff members.
        If a staff member is deactivated, their 'is_staff' dashboard access must be revoked.
        """
        # Security Check: Ensure admin belongs to the same NGO
        if admin_user.ngo != staff_instance.ngo:
            return False, "Unauthorized: Tenant mismatch."

        staff_instance.is_active = is_active
        staff_instance.save()

        # If deactivated, revoke system-level staff access
        if not is_active:
            user = staff_instance.user
            user.is_staff = False
            user.save(update_fields=['is_staff'])
            
            log_identity_audit(admin_user, "STAFF_DEACTIVATION", f"Access revoked for {user.full_name}")
        
        return True, "Staff status updated."

class PermissionService:
    """
    SRS Section 3.4.2.5: PBAC (Permission-Based Access Control).
    Manages granular access rights with strict multi-tenant isolation.
    """
    @staticmethod
    @transaction.atomic
    def grant_permission(granted_by, target_user, permission_name):
        """
        Safely assigns a granular permission to a user.
        Checks for tenant boundaries and prevents duplicate assignments.
        """
        try:
            permission = Permission.objects.get(permission_name=permission_name)

            # 1. SECURITY: Tenant Isolation Check
            # A Head Admin can ONLY grant permissions to staff within their own NGO.
            if not granted_by.is_superuser:
                if granted_by.ngo != target_user.ngo:
                    return False, "Authorization Error: Cannot manage permissions for another NGO's staff."

            # 2. SECURITY: Prevent Self-Authorization
            if granted_by == target_user:
                return False, "Security Violation: Administrators cannot grant permissions to themselves."

            # 3. ASSIGNMENT: Get or Create permission bridge
            user_perm, created = UserPermission.objects.get_or_create(
                user=target_user, 
                permission=permission, 
                defaults={'granted_by': granted_by}
            )

            if not created: 
                return False, "User already possesses this specific permission."
            
            # 4. AUDIT: Immutable record of the grant
            log_identity_audit(
                granted_by, 
                "PERMISSION_GRANT", 
                f"Permission '{permission_name}' granted to {target_user.full_name}."
            )
            return True, "Permission successfully granted."

        except Permission.DoesNotExist:
            return False, f"Permission type '{permission_name}' not found in system."

class ComplianceService:
    """
    SRS Section 3.6.3: The 'Midnight Policeman' Hard-Lock Logic.
    Automatically locks NGOs that fail to submit Proof of Disbursement (PoD) within 30 days.
    """
    @staticmethod
    @transaction.atomic
    def run_daily_lock_check():
        """
        Scheduled Task Logic: Finds overdue campaigns and locks the responsible NGO.
        - Deadline: 30 days after campaign completion (C.COMPLIANCE['POD_DUE_DAYS']).
        """
        # Calculate the 30-day cutoff point
        deadline = timezone.now() - timedelta(days=C.COMPLIANCE['POD_DUE_DAYS'])

        # Find NGOs with: 
        # 1. Completed campaigns 
        # 2. Older than 30 days 
        # 3. No PoD submitted
        ngos_to_lock = NGO.objects.filter(
            associated_campaigns__status='COMPLETED',
            associated_campaigns__completed_at__lte=deadline,
            associated_campaigns__pod_submitted=False,
            is_locked=False # Only target NGOs not already locked
        ).distinct()

        lock_count = 0
        for ngo in ngos_to_lock:
            ngo.is_locked = True
            ngo.save(update_fields=['is_locked'])
            
            # Record why the institution was locked for ACSO compliance
            log_identity_audit(
                ngo.admin_user, 
                "INSTITUTIONAL_LOCK", 
                f"NGO '{ngo.ngo_name}' locked due to PoD compliance failure (FR-2.4)."
            )
            lock_count += 1
            
        return lock_count

class GovernanceService:
    """
    SRS Chapter 3: Institutional Handover & Admin Management.
    Handles high-level organizational changes.
    """
    @staticmethod
    @transaction.atomic
    def update_ngo_admin(ngo, new_admin, updated_by):
        """
        Transfers NGO Head Admin responsibilities.
        Updates both the NGO entity and the User profile.
        """
        old_admin = ngo.admin_user

        # 1. Promote new admin to staff status if not already
        new_admin.is_staff = True
        new_admin.ngo = ngo
        new_admin.mfa_enabled = True # Mandatory for NGO Head
        new_admin.save()

        # 2. Perform the handover on the NGO model
        ngo.admin_user = new_admin
        ngo.save(update_fields=['admin_user'])

        # 3. Audit log for governance transparency
        log_identity_audit(
            updated_by, 
            "GOVERNANCE_CHANGE", 
            f"Admin Transfer for {ngo.ngo_name}: From {old_admin.full_name} to {new_admin.full_name}"
        )
        return ngo
class ReputationService:
    """
    SRS Section 5.1.2: Fraud Prevention & Reputation Tracking.
    Implements multi-tenant local blacklisting and automated global banning.
    """
    @staticmethod
    @transaction.atomic
    def blacklist_user_locally(reviewer, target_user, reason):
        """
        1. NGO-Level Blacklist (Local Block)
        2. Reputation Counter (Threshold Logic)
        3. Automated Global Ban (System Block)
        """
        # ሀ. Local Blacklist መመዝገብ (Avoid duplicates with get_or_create)
        NGOBlacklist.objects.get_or_create(
            ngo=reviewer.ngo,
            user=target_user,
            defaults={
                'reason': reason, 
                'reviewer': reviewer
            }
        )

        # ለ. ቆጠራ (ስንት NGOዎች ብላክሊስት አድርገውታል?)
        # .distinct('ngo') መጠቀሙ አንድ NGO ደጋግሞ ሪፖርት ቢያደርግ እንደ አንድ እንዲቆጠር ያደርጋል
        blacklist_count = NGOBlacklist.objects.filter(user=target_user).values('ngo').distinct().count()

        # ሐ. Threshold Logic
        if blacklist_count == 2:
            # ማስጠንቀቂያ መላክ (Notification Module ሲሰራ እዚህ ይጠራል)
            log_identity_audit(target_user, "SECURITY_WARNING", f"Reached {blacklist_count} NGO blocks. Warning issued.")
            # TODO: apps.notifications.services.send_warning(target_user)

        elif blacklist_count >= 3:
            # Global Ban Execution
            target_user.is_active = False
            target_user.save(update_fields=['is_active'])
            
            # Fayda ID-ውን ለዘላለም ማገድ (መታወቂያው ካለ ብቻ)
            # በ User ሞዴልህ ላይ 'fayda_status' ስላለ እሱን ቼክ እናደርጋለን
            if target_user.fayda_status:
                # ማሳሰቢያ፡ በ User ሞዴልህ ላይ 'fayda_id_hash' የሚል ፊልድ መኖሩን እርግጠኛ ሁን
                fayda_val = getattr(target_user, 'fayda_id_hash', f"UNKNOWN_{target_user.user_id}")
                GlobalFaydaBlacklist.objects.get_or_create(
                    fayda_id_hash=fayda_val,
                    defaults={
                        'reason': f"Automated Ban: Flagged by {blacklist_count} separate NGOs.", 
                        'original_user': target_user
                    }
                )
            
            log_identity_audit(target_user, "GLOBAL_BAN_EXECUTED", f"User deactivated after {blacklist_count} reports.")
            
        return blacklist_count