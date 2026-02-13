from django.db import transaction
from django.utils import timezone
from django.core.cache import cache
from datetime import timedelta
from core import constants as C
from .models import NGO, NGOStaff, User, Permission, UserPermission,NGOBlacklist, GlobalFaydaBlacklist
from django.db import transaction
from rest_framework import serializers
from .utils import (
    log_identity_audit, 
    set_cached_verification_status, 
    check_fayda_circuit_breaker
)

import random
from django.core.mail import send_mail
from django.conf import settings

class IdentityVerificationService:
    """
    SRS Section 3.4.2.1: Unified Identity Verification.
    Handles Progressive KYC (Level 1 -> Level 2), Email OTP, and Fayda API Integration.
    """

    @staticmethod
    @transaction.atomic
    def register_local_user(user_data):
        """
        NEW: Handles local account creation and triggers verification.
        Refactored from UserSerializer.create for better SOC (Separation of Concerns).
        """
        password = user_data.pop('password', None)
        user_data['trust_level'] = C.TRUST_LEVELS['BASIC']
        
        # 1. Create the User record
        user = User.objects.create(**user_data)
        
        # 2. Securely set password
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        
        user.save()

        # 3. Trigger Email OTP if email is provided
        if user.email:
            IdentityVerificationService.send_otp_email(user)
            
        log_identity_audit(user, "LOCAL_REGISTRATION", "Account created successfully. OTP triggered.")
        return user

    @staticmethod
    def send_otp_email(user):
        """
        NEW: Generates a 6-digit OTP and sends it via Django's email backend.
        """
        otp_code = str(random.randint(100000, 999999))
        cache_key = f"email_otp_{user.email}"
        
        # Store in cache for 10 minutes (600 seconds)
        cache.set(cache_key, otp_code, timeout=600) 

        # Task: In production, move this to a Celery worker
        send_mail(
            subject="EthioTrust - Verify Your Email",
            message=f"Your verification code is: {otp_code}. It will expire in 10 minutes.",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=True,
        )
        return True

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
        
        user = User.objects.filter(social_id=social_id, auth_provider=provider).first()
        
        if not user:
            if email and User.objects.filter(email=email).exists():
                user = User.objects.get(email=email)

                ### አዲስ የተጨመረ - ተጠቃሚው ከታገደ እንዳይገባ ይከለክላል
                if not user.is_active:
                    raise serializers.ValidationError("This account has been deactivated.")

                user.social_id = social_id
                user.auth_provider = provider
                user.save(update_fields=['social_id', 'auth_provider'])
                log_identity_audit(user, "SOCIAL_LINKING", f"Linked {provider} to existing email account.")
            else:
                user = User.objects.create(
                    full_name=profile_data.get('full_name'),
                    email=email,
                    social_id=social_id,
                    auth_provider=provider,
                    trust_level=C.TRUST_LEVELS['BASIC'],
                    is_staff=False 
                )
                user.set_unusable_password() 
                user.save()
                log_identity_audit(user, "SOCIAL_REGISTRATION", f"User joined via {provider}.")
        
        ### አዲስ የተጨመረ - ተጠቃሚው Active መሆኑን አረጋግጦ መመለስ
        if user and not user.is_active:
             raise serializers.ValidationError("Account is disabled.")
             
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
    Institutional Onboarding & Governance Service (SRS Section 3.4.2.2).
    Manages the lifecycle of activating NGOs and enforcing security policies.
    """

    @staticmethod
    @transaction.atomic
    def onboard_ngo(onboarded_by, ngo_data):
        """
        Finalizes the onboarding process for a new NGO.
        
        Business Logic:
        - Creates the NGO institutional entity.
        - Establishes Multi-Tenant isolation by linking the Head Admin to the NGO.
        - Enforces mandatory MFA and 'is_staff' status for high-privileged roles.
        - Registers the Admin in the NGO_STAFF table for workforce management.
        """
        
        # 1. Extract Many-to-Many fields and the Head Admin object
        # Popping these prevents errors during the NGO object creation
        admin_user = ngo_data.pop('admin_user')
        supported_sectors = ngo_data.pop('supported_sectors', [])
        
        # 2. Assign System-Generated Metadata
        ngo_data['activated_at'] = timezone.now()
        ngo_data['onboarded_by'] = onboarded_by
        ngo_data['admin_user'] = admin_user
        
        # 3. Create the NGO Instance
        ngo = NGO.objects.create(**ngo_data)
        
        # 4. Assign authorized Campaign Sectors (M2M Relationship)
        if supported_sectors:
            ngo.supported_sectors.set(supported_sectors)

        # 5. Security Enforcement & Identity Linking (SRS 5.1.1)
        # Link the admin user to the NGO for data isolation
        admin_user.ngo = ngo           
        admin_user.is_staff = True     
        admin_user.mfa_enabled = True  # High-privilege accounts must maintain MFA
        admin_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 6. Assign Core Management Role in NGO_STAFF (CRITICAL)
        # This allows the Head Admin to manage other staff members and review campaigns
        NGOStaff.objects.get_or_create(
            ngo=ngo,
            user=admin_user,
            defaults={
                'staff_role': C.ROLES['REVIEWER'], # Defaulting to highest role
                'can_approve': True,               # Permission to approve disbursements/campaigns
                'onboarded_by': onboarded_by
            }
        )

        # 7. Audit Logging for Compliance (SRS 5.1.2-A)
        log_identity_audit(
            onboarded_by, 
            "NGO_ONBOARDING", 
            f"Institutional activation finalized for '{ngo.ngo_name}'. "
            f"Admin {admin_user.full_name} linked to tenant ID: {ngo.ngo_id}"
        )
        
        return ngo
class StaffService:
    """
    SRS Section 3.4.2.3: NGO Workforce Management.
    Handles recruitment, role-based permission enforcement, and lifecycle management.
    """

    @staticmethod
    @transaction.atomic
    def add_staff(admin_user, target_user, role, can_approve=False):
        """
        Finalized Recruitment Logic for EthioTrust.
        - Enforces Multi-Tenant isolation.
        - Elevates User to Staff status with mandatory MFA.
        - Grants 'can_approve' ONLY to Reviewers for campaign activation.
        """
        # 1. Multi-tenant Verification: Ensure user isn't already staff at another NGO
        if target_user.ngo and target_user.ngo != admin_user.ngo:
            return None, f"Identity Conflict: User is already affiliated with {target_user.ngo.ngo_name}."

        # 2. Update User Identity (Security Elevation)
        target_user.ngo = admin_user.ngo
        target_user.is_staff = True
        target_user.mfa_enabled = True  # Mandatory for institutional accounts (SRS 5.1.1)
        target_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 3. Role-Based Permission Enforcement
        # Although the Serializer handles this, we enforce it here as a second layer of security.
        # Accountants NEVER get can_approve power in EthioTrust.
        final_approval_power = can_approve if role == C.ROLES['REVIEWER'] else False

        # 4. Create the NGOStaff linkage
        staff = NGOStaff.objects.create(
            ngo=admin_user.ngo,
            user=target_user,
            staff_role=role,
            can_approve=final_approval_power,
            onboarded_by=admin_user
        )

        # 5. Professional Email Notification
        send_mail(
            subject="EthioTrust - NGO Staff Assignment",
            message=(f"Hello {target_user.full_name},\n\n"
                     f"You have been successfully onboarded as a {role} for {admin_user.ngo.ngo_name}.\n"
                     "You can now access your institutional dashboard using your verified phone number.\n\n"
                     "Best regards,\nEthioTrust Team"),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[target_user.email],
            fail_silently=True,
        )

        # 6. Immutable Audit Trail (SRS 5.1.2-A)
        log_identity_audit(
            admin_user, 
            "STAFF_RECRUITMENT", 
            f"Assigned {role} role (Approve: {final_approval_power}) to {target_user.full_name}"
        )
        
        return staff, "Staff successfully added."

    @staticmethod
    @transaction.atomic
    def update_staff_status(admin_user, staff_instance, is_active):
        """
        Handles staff deactivation (UC-02).
        Revokes dashboard access if the staff member is deactivated.
        """
        # Security Check: Ensure the admin belongs to the same NGO as the staff member
        if admin_user.ngo != staff_instance.ngo:
            return False, "Unauthorized: Tenant mismatch."

        staff_instance.is_active = is_active
        staff_instance.save(update_fields=['is_active'])

        # Business Rule: If deactivated at NGO level, revoke system-wide staff status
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