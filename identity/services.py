"""
Identity and Verification Services for EthioTrust.

This module implements core business logic for user lifecycle management, 
National ID (Fayda) integration, and multi-tenant NGO onboarding.
Reference: SRS Chapter 4 (Identity & Access Management).
"""

import uuid
import logging
import random
import hashlib
import pyotp
import requests
from datetime import timedelta

from django.db import transaction, IntegrityError
from django.utils import timezone
from django.core.cache import cache
from django.core.mail import send_mail
from django.conf import settings
from django.contrib.auth import get_user_model

# Core Exceptions & Constants
from core import constants as C
from core.exceptions import (
    IdentityError, 
    ServiceUnavailableError, 
    PermissionDeniedError, 
    ComplianceError
)

# Local Module Models
from .models import (
    NGO, 
    NGOStaff, 
    Permission, 
    UserPermission, 
    NGOBlacklist, 
    GlobalFaydaBlacklist
)

# Cross-Module Service Integration
from audit.services import AuditService
from .integration.fayda import FaydaAPI

# Utility Functions
from .utils import (
    log_identity_audit, 
    set_cached_verification_status, 
    check_fayda_circuit_breaker
)

# Logger initialization for business logic auditing
logger = logging.getLogger('identity_service')
User = get_user_model()

class IdentityVerificationService:
    """
    SRS Section 3.4.2.1: Unified Identity Verification.
    Handles Progressive KYC (Level 1 -> Level 2), Email OTP, and Fayda API Integration.
    """

    @staticmethod
    def verify_and_consume_otp(email, code):
        """
        Validates the OTP code and deletes it immediately after a successful match (Single-use).
        """
        cache_key = f"email_otp_{email}"
        cached_otp = cache.get(cache_key)
        
        if cached_otp and str(cached_otp) == str(code):
            cache.delete(cache_key)
            return True
        return False

    @staticmethod
    @transaction.atomic
    def register_local_user(user_data):
        """
        Handles initial user registration (Level 1).
        Checks for existing accounts, banned status, and triggers OTP dispatch.
        """
        email = user_data.get('email')
        password = user_data.pop('password', None)
        
        # Check if user already exists
        user = User.objects.filter(email=email).first()
        
        # Security Check: Prevent banned users from re-registering
        if user and user.is_banned:
            log_identity_audit(user, "BANNED_REGISTRATION_ATTEMPT", "Access denied for banned entity.")
            raise IdentityError(
                detail="This account is banned due to compliance violations. Registration is not permitted.", 
                code="account_banned"
            )

        if user:
            # If user exists but is not yet active, update their information
            if not user.is_active:
                for attr, value in user_data.items():
                    setattr(user, attr, value)
                if password:
                    user.set_password(password)
                user.save()
            else:
                # Active user already registered
                raise IdentityError(
                    detail="This email address is already registered.", 
                    code="email_exists"
                )
        else:
            # Create a new inactive user record
            user = User.objects.create(is_active=False, is_banned=False, **user_data)
            if password:
                user.set_password(password)
            user.save()

        # Dispatch verification OTP
        IdentityVerificationService.send_otp_email(user)
        return user
   
    @staticmethod
    def send_otp_email(user):
        """
        Generates a 6-digit OTP and dispatches it via the configured email backend.
        Stores the OTP in cache for 10 minutes.
        """
        otp_code = str(random.randint(100000, 999999))
        cache_key = f"email_otp_{user.email}"
        
        cache.set(cache_key, otp_code, timeout=600) 

        send_mail(
            subject="EthioTrust - Verify Your Email",
            message=f"Your verification code is: {otp_code}. It will expire in 10 minutes.",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )
        return True

    @staticmethod
    @transaction.atomic
    def upgrade_to_level_2(user, fayda_id):
        """
        UC-01: Upgrades user to Trust Level 2 using National ID (Fayda).
        Enforces Circuit Breaker patterns and ensures data consistency.
        """
        # 1. Circuit Breaker Check
        if not check_fayda_circuit_breaker():
            AuditService.log_action(
                actor=user,
                action_type="VERIFICATION_HALTED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"reason": "Fayda API Circuit is OPEN"}
            )
            raise ServiceUnavailableError(
                detail="Fayda verification service is temporarily unavailable. Please try again later.",
                code="fayda_service_unavailable"
            )

        # 2. Fayda API Integration
        fayda_api = FaydaAPI()
        fayda_data = fayda_api.verify_identity(fayda_id)

        if not fayda_data:
            fail_count = cache.get("fayda_failure_count", 0) + 1
            cache.set("fayda_failure_count", fail_count, timeout=C.RESILIENCE['RETRY_DELAY_SEC'])
            
            AuditService.log_action(
                actor=user,
                action_type="IDENTITY_UPGRADE_FAILED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"reason": "Fayda ID not found or API timeout"}
            )
            raise IdentityError(detail="Fayda identification records not found.")

        # 3. Legal Name Consistency Check
        if not IdentityVerificationService._is_name_compatible(user.full_name, fayda_data['full_name']):
             AuditService.log_action(
                actor=user,
                action_type="VERIFICATION_REJECTED",
                table_name="USER",
                target_id=user.user_id,
                old_val={"input_name": user.full_name},
                new_val={"legal_name": fayda_data['full_name'], "reason": "Name mismatch with Fayda records"}
             )
             raise IdentityError(detail="The name provided does not match the legal name on the National ID.")

        try:
            # 4. Persistence and Trust Level Elevation
            user.fayda_id = fayda_id
            user.fayda_status = True
            user.trust_level = C.TRUST_LEVELS['VERIFIED']
            user.full_name = fayda_data['full_name'] 
            user.save(update_fields=['fayda_id', 'fayda_status', 'trust_level', 'full_name'])

            # 5. Clean cache and reset circuit failure count
            set_cached_verification_status(user.user_id, "VERIFIED")
            cache.delete("fayda_failure_count")

            # 6. Success Audit
            AuditService.log_action(
                actor=user,
                action_type="IDENTITY_UPGRADE_SUCCESS",
                table_name="USER",
                target_id=user.user_id,
                new_val={"trust_level": "LEVEL_2", "method": "FAYDA_API"}
            )
            return user, "Success"

        except IntegrityError:
            AuditService.log_action(
                actor=user,
                action_type="IDENTITY_UPGRADE_FAILED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"reason": "Duplicate Fayda ID detected", "fayda_id": "REDACTED"}
            )
            raise IdentityError(detail="This National ID (Fayda) is already linked to another account.")

    @staticmethod
    def _is_name_compatible(current_name, legal_name):
        """
        Ensures name compatibility by ignoring whitespace and comparing the first 3 characters.
        """
        if not current_name or not legal_name:
            return False
            
        clean_current = current_name.strip().lower()
        clean_legal = legal_name.strip().lower()
        
        return clean_legal.startswith(clean_current[:3])
class SocialAuthService:
    """
    Handles Chapter 2.1: Password-less Social Authentication.
    Manages OAuth2 token verification, account linking, and conflict resolution.
    """

    @staticmethod
    def verify_social_token(provider, token):
        """
        Validates the OAuth2 token with third-party providers (Google/Facebook).
        Returns standardized profile data if valid, else None.
        """
        try:
            if provider == 'google':
                # Verify token with Google's tokeninfo endpoint
                response = requests.get(
                    f"https://oauth2.googleapis.com/tokeninfo?id_token={token}", 
                    timeout=5
                )
                if response.status_code == 200:
                    data = response.json()
                    return {
                        'social_id': data['sub'], 
                        'email': data.get('email'), 
                        'full_name': data.get('name')
                    }
            
            elif provider == 'facebook':
                # Verify token with Facebook's Graph API
                response = requests.get(
                    f"https://graph.facebook.com/me?fields=id,name,email&access_token={token}", 
                    timeout=5
                )
                if response.status_code == 200:
                    data = response.json()
                    return {
                        'social_id': data['id'], 
                        'email': data.get('email'), 
                        'full_name': data.get('name')
                    }
        except Exception as e:
            logger.error(f"Social Verification Infrastructure Error: {str(e)}")
        
        return None

    @staticmethod
    @transaction.atomic
    def register_or_login_social(provider, token):
        """
        Orchestrates the social authentication flow.
        Handles new registrations, existing account linking, and banned user enforcement.
        """
        profile_data = SocialAuthService.verify_social_token(provider, token)
        if not profile_data:
            raise IdentityError(
                detail="Social authentication failed. Invalid or expired token.", 
                code="invalid_social_token"
            )

        social_id = profile_data.get('social_id')
        email = profile_data.get('email')
        full_name = profile_data.get('full_name') or f"{provider}_user_{social_id[:8]}"

        # 1. Email Placeholder Logic: Handle cases where providers don't return an email
        is_profile_complete = True
        if not email:
            email = f"{social_id}@{provider}.temporary"
            is_profile_complete = False 

        # 2. Multi-stage User Lookup
        # First, check for an existing social link for this provider
        user = User.objects.filter(social_id=social_id, auth_provider=provider).first()
        
        # If not found, attempt to match via email for conflict resolution
        if not user and is_profile_complete:
            user = User.objects.filter(email=email).first()

        # 3. Security Enforcement: Block access for banned entities
        if user and user.is_banned:
            AuditService.log_action(
                actor=None, 
                action_type="BANNED_SOCIAL_LOGIN_ATTEMPT",
                table_name="USER",
                new_val={"email": email, "provider": provider, "status": "DENIED"}
            )
            raise IdentityError(
                detail="This account has been banned due to policy violations.", 
                code="account_banned"
            )

        action = "SOCIAL_LOGIN" # Default action state
        
        if user:
            # 4. Account Linking: Update local user with social ID if not already linked
            if not user.social_id:
                user.social_id = social_id
                user.auth_provider = provider
                user.save()
                action = "SOCIAL_ACCOUNT_LINKING"
        else:
            # 5. Registration: Create new user if no match found
            user = User.objects.create(
                full_name=full_name,
                email=email,
                social_id=social_id,
                auth_provider=provider,
                is_active=True,
                is_profile_complete=is_profile_complete
            )
            # Enforce password-less security policy
            user.set_unusable_password()
            user.save()
            action = "SOCIAL_REGISTRATION"

        # 6. Centralized Audit Logging
        AuditService.log_action(
            actor=user,
            action_type=action,
            table_name="USER",
            target_id=user.user_id,
            new_val={
                "provider": provider, 
                "email": user.email,
                "registration_status": action
            }
        )

        return user
class ProfileService:
    """
    Handles User-driven security settings and Staff Policy Enforcement.
    Manages Multi-Factor Authentication (MFA) lifecycle and risk monitoring.
    """

    @staticmethod
    def verify_mfa_code(user, code):
        """
        Validates the MFA challenge based on the user's preferred method (TOTP or EMAIL).
        """
        if not code:
            return False

        if user.mfa_type == 'TOTP':
            totp = pyotp.totp.TOTP(user.mfa_secret)
            return totp.verify(code)
            
        elif user.mfa_type == 'EMAIL':
            # Verify and consume the OTP via the centralized verification service
            return IdentityVerificationService.verify_and_consume_otp(user.email, code)
            
        return False

    @staticmethod
    @transaction.atomic
    def toggle_mfa(user, enable=True, mfa_type='EMAIL', verification_code=None):
        """
        Orchestrates the MFA enabling/disabling process with institutional policy checks.
        Ensures that NGO Staff cannot disable mandatory security features.
        """
        # 1. Staff Policy Check & Risk Alert
        # Institutional staff are restricted from disabling MFA as per security guidelines.
        if not enable and user.is_staff:
            AuditService.create_risk_alert(
                campaign=None,
                alert_type="MFA_POLICY_VIOLATION_ATTEMPT",
                risk_level="MEDIUM",
                description=f"NGO Staff member {user.full_name} attempted to disable MFA."
            )
            raise IdentityError(
                detail="Security Policy Violation: NGO Staff are not permitted to disable MFA.", 
                code="mfa_policy_violation"
            )

        # 2. Challenge Phase: Initial request triggers a verification code dispatch
        if not verification_code:
            IdentityVerificationService.send_otp_email(user)
            raise IdentityError(
                detail="Verification required: Please enter the code sent to your email to proceed.", 
                code="verification_required"
            )

        # 3. Code Validation
        if not ProfileService.verify_mfa_code(user, verification_code):
            raise IdentityError(
                detail="Invalid verification code. Please try again.", 
                code="invalid_verification_code"
            )

        # 4. Apply Security Changes
        if enable:
            user.mfa_type = mfa_type
            # Initialize secret if switching to Authenticator App (TOTP)
            if mfa_type == 'TOTP' and not user.mfa_secret:
                user.mfa_secret = pyotp.random_base32()
            user.save(update_fields=['mfa_type', 'mfa_secret'])
            return user
        else:
            # Audit and log the disabling of MFA for accountability
            user.mfa_enabled = False
            user.save(update_fields=['mfa_enabled'])
            
            AuditService.log_action(
                actor=user,
                action_type="MFA_DISABLED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"reason": "Manual User Request"}
            )
            return user

    @staticmethod
    @transaction.atomic
    def confirm_and_enable_mfa(user, code):
        """
        Finalizes the MFA setup by verifying the code and activating the mfa_enabled flag.
        """
        is_valid = ProfileService.verify_mfa_code(user, code)
        
        if is_valid:
            user.mfa_enabled = True 
            user.save(update_fields=['mfa_enabled'])

            AuditService.log_action(
                actor=user,
                action_type="MFA_ENABLED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"mfa_type": user.mfa_type, "status": "ACTIVE"}
            )
            return True, "MFA successfully activated."
        
        return False, "Incorrect verification code. Activation failed."

    @staticmethod
    def get_totp_uri(user):
        """
        Generates a provisioning URI for TOTP applications (e.g., Google Authenticator).
        To be consumed by the frontend for QR Code generation.
        """
        if not user.mfa_secret:
            return None
            
        return pyotp.totp.TOTP(user.mfa_secret).provisioning_uri(
            name=user.email, 
            issuer_name="EthioTrust"
        )



class NGOService:
    """
    Institutional Onboarding & Governance Service (SRS Section 3.4.2.2).
    Orchestrates the creation and initial configuration of NGO entities while 
    enforcing multi-tenant isolation and security mandates.
    """

    @staticmethod
    @transaction.atomic
    def onboard_ngo(onboarded_by, ngo_data):
        """
        Executes the full onboarding flow for a new NGO.
        Enforces Superuser-only privileges and Fayda-linked administration.
        """
        # 1. SECURITY: Authorization Check (Only Superusers can onboard NGOs)
        if not onboarded_by.is_superuser:
            raise PermissionDeniedError(
                detail="Administrative privileges are required to register an NGO.",
                code="insufficient_privileges"
            )

        # 2. Extract Administrative and Categorical Relations
        admin_user = ngo_data.pop('admin_user')
        supported_sectors = ngo_data.pop('supported_sectors', [])

        # 3. IDENTITY VALIDATION (Security & Conflict Resolution)
        # Rule 1: The Head Admin must be Fayda-verified (Trust Level 2)
        if admin_user.trust_level < C.TRUST_LEVELS['VERIFIED']:
            raise IdentityError(
                detail=f"The designated admin ({admin_user.full_name}) must complete National ID (Fayda) verification first.",
                code="admin_not_verified"
            )
        
        # Rule 2: Tenant Isolation (User cannot be affiliated with multiple NGOs)
        if admin_user.ngo is not None:
            raise ComplianceError(
                detail=f"User {admin_user.full_name} is already affiliated with another organization.",
                code="user_already_affiliated"
            )

        # 4. NGO Creation and Initialization
        ngo_data['activated_at'] = timezone.now()
        ngo_data['onboarded_by'] = onboarded_by
        ngo_data['admin_user'] = admin_user
        
        ngo = NGO.objects.create(**ngo_data)
        
        # Link specialized sectors (e.g., Medical, Relief, Education)
        if supported_sectors:
            ngo.supported_sectors.set(supported_sectors)

        # 5. SECURITY ENFORCEMENT (SRS 5.1.1: Mandatory Staff Hardening)
        # Link user to entity and enforce institutional security policies
        admin_user.ngo = ngo            
        admin_user.is_staff = True      
        admin_user.mfa_enabled = True  # Mandatory for staff
        admin_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 6. INSTITUTIONAL LINK: Assign Head Admin role in NGOStaff table
        NGOStaff.objects.get_or_create(
            ngo=ngo,
            user=admin_user,
            defaults={
                'staff_role': C.ROLES['REVIEWER'],
                'can_approve': True,
                'onboarded_by': onboarded_by
            }
        )

        # 7. CENTRALIZED AUDIT LOGGING
        # Records institutional activation for forensic and regulatory auditing
        AuditService.log_action(
            actor=onboarded_by,
            action_type="NGO_ACTIVATION",
            table_name="NGO",
            target_id=ngo.ngo_id,
            new_val={
                "ngo_name": ngo.ngo_name,
                "admin_user": admin_user.full_name,
                "admin_id": admin_user.user_id,
                "license_number": ngo.license_number,
                "chapa_subaccount": getattr(ngo, 'chapa_subaccount_id', 'PENDING')
            }
        )
        
        return ngo
class StaffService:
    """
    SRS Section 3.4.2.3: NGO Workforce Management.
    Handles recruitment, status updates, and institutional offboarding.
    Ensures multi-tenant data isolation and security compliance.
    """

    @staticmethod
    @transaction.atomic
    def add_staff(admin_user, target_user, staff_data):
        """
        Recruits a user into an NGO. Enforces mandatory MFA for staff and 
        records the event for institutional auditing.
        """
        role = staff_data.get('staff_role')
        requested_approve = staff_data.get('can_approve', False)

        # 1. Multi-tenant Verification (Security Check)
        # Prevents a user from being affiliated with more than one NGO simultaneously.
        if target_user.ngo and target_user.ngo != admin_user.ngo:
            raise ComplianceError(
                detail=f"This user is already affiliated with {target_user.ngo.ngo_name}.",
                code="tenant_conflict"
            )

        # 2. Business Rule Enforcement (Single Source of Truth)
        # Only users with the 'REVIEWER' role can be granted approval power.
        final_approval_power = requested_approve if role == C.ROLES['REVIEWER'] else False

        # 3. Update User Identity and Security Status
        target_user.ngo = admin_user.ngo
        target_user.is_staff = True
        target_user.mfa_enabled = True  # Security Enforcement (SRS 5.1.1)
        target_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 4. Create the formal NGOStaff record (Institutional Linkage)
        staff = NGOStaff.objects.create(
            ngo=admin_user.ngo,
            user=target_user,
            staff_role=role,
            can_approve=final_approval_power,
            onboarded_by=admin_user
        )

        # 5. Professional Email Notification Dispatch
        send_mail(
            subject="EthioTrust - NGO Staff Assignment",
            message=(f"Hello {target_user.full_name},\n\n"
                     f"You have been successfully onboarded as a {role} for {admin_user.ngo.ngo_name}."),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[target_user.email],
            fail_silently=True,
        )

        # 6. CENTRALIZED AUDIT LOGGING
        AuditService.log_action(
            actor=admin_user,
            action_type="STAFF_RECRUITMENT",
            table_name="NGO_STAFF",
            target_id=staff.staff_id,
            new_val={
                "staff_name": target_user.full_name,
                "role": role,
                "can_approve": final_approval_power,
                "organization": admin_user.ngo.ngo_name
            }
        )
        
        return staff

    @staticmethod
    @transaction.atomic
    def update_staff_status(admin_user, staff_instance, is_active):
        """
        Handles staff deactivation (Active/Inactive) while maintaining 
        strict tenant boundaries.
        """
        # Ensure the admin is managing staff within their own organization
        if admin_user.ngo != staff_instance.ngo:
            raise PermissionDeniedError(detail="You do not have permission to modify staff from another NGO.")

        staff_instance.is_active = is_active
        staff_instance.save(update_fields=['is_active'])

        user = staff_instance.user
        if not is_active:
            user.is_staff = False
            user.save(update_fields=['is_staff'])
            
            # Centralized Audit for deactivation
            AuditService.log_action(
                actor=admin_user,
                action_type="STAFF_DEACTIVATION",
                table_name="NGO_STAFF",
                target_id=staff_instance.staff_id,
                new_val={"status": "INACTIVE", "user": user.full_name}
            )
        
        return True

    @staticmethod
    @transaction.atomic
    def demote_to_normal_user(admin_user, staff_instance):
        """
        Completely decouples a staff member from the organization, revokes 
        all institutional permissions, and reverts them to a regular user status.
        """
        if admin_user.ngo != staff_instance.ngo:
            raise PermissionDeniedError(detail="Unauthorized: You cannot offboard staff from other organizations.")

        target_user = staff_instance.user
        old_role = staff_instance.staff_role
        
        # 1. Institutional Revocation
        target_user.is_staff = False
        target_user.ngo = None 
        target_user.save(update_fields=['is_staff', 'ngo'])

        # 2. Identity Clean-up: Purge all specific UserPermissions linked to the role
        UserPermission.objects.filter(user=target_user).delete()

        # 3. CENTRALIZED AUDIT LOGGING (Compliance Audit)
        AuditService.log_action(
            actor=admin_user,
            action_type="STAFF_REMOVAL",
            table_name="USER",
            target_id=target_user.user_id,
            old_val={"organization": admin_user.ngo.ngo_name, "role": old_role},
            new_val={"is_staff": False, "ngo": None, "status": "REVERTED_TO_NORMAL"}
        )
        
        return True
class PermissionService:
    """
    SRS Section 3.4.2.5: PBAC (Permission-Based Access Control).
    Manages granular authority assignment and ensures strict security boundaries 
    between different entities.
    """

    @staticmethod
    @transaction.atomic
    def grant_permission(granted_by, target_user, permission_name):
        """
        Assigns a specific system permission to a user.
        Enforces isolation rules and prevents administrative self-elevation.
        """
        try:
            # 1. VALIDATION: Ensure the permission exists in the system registry
            permission = Permission.objects.get(permission_name=permission_name)

            # 2. SECURITY: Tenant Isolation Check
            # Non-superusers can only manage permissions within their own organization.
            if not granted_by.is_superuser:
                if granted_by.ngo != target_user.ngo:
                    raise PermissionDeniedError(
                        detail="Access Denied: You cannot manage permissions for members of another NGO.",
                        code="tenant_isolation_breach"
                    )

            # 3. SECURITY: Separation of Duties (Anti-Self-Authorization)
            # Prevents administrators from granting additional privileges to themselves.
            if granted_by == target_user:
                raise PermissionDeniedError(
                    detail="Security Policy Violation: Self-authorization is strictly prohibited.",
                    code="self_authorization_denied"
                )

            # 4. ASSIGNMENT: Grant permission if it doesn't already exist
            user_perm, created = UserPermission.objects.get_or_create(
                user=target_user, 
                permission=permission, 
                defaults={'granted_by': granted_by}
            )

            if not created: 
                raise ComplianceError(
                    detail="Assignment Failed: The user already possesses this permission.",
                    code="duplicate_permission"
                )
            
            # 5. CENTRALIZED AUDIT LOGGING
            # Records administrative decisions for forensic and compliance auditing.
            AuditService.log_action(
                actor=granted_by,
                action_type="PERMISSION_GRANT",
                table_name="USER_PERMISSIONS",
                target_id=getattr(user_perm, 'id', None),
                new_val={
                    "permission_name": permission_name,
                    "granted_to": target_user.full_name,
                    "target_user_id": target_user.user_id,
                    "module_tag": permission.module_tag
                }
            )
            
            return True

        except Permission.DoesNotExist:
            raise ComplianceError(
                detail=f"Permission definition '{permission_name}' not found in the system.",
                code="permission_not_found"
            )
class ComplianceService:
    """
    SRS Section 3.6.3: The 'Midnight Policeman' Hard-Lock Logic.
    Enforces institutional accountability by locking NGOs that fail to 
    submit Proof of Donation (PoD) within the designated grace period.
    """

    @staticmethod
    @transaction.atomic
    def run_daily_lock_check():
        """
        Automated background task to enforce compliance.
        Identifies and locks NGOs with overdue PoD reports for completed campaigns.
        """
        # Calculate the deadline based on system compliance constants
        deadline = timezone.now() - timedelta(days=C.COMPLIANCE['POD_DUE_DAYS'])

        # Query NGOs that have completed campaigns past the deadline without PoD submission
        ngos_to_lock = NGO.objects.filter(
            sponsored_campaigns__status='COMPLETED', 
            sponsored_campaigns__end_date__lte=deadline,
            sponsored_campaigns__pod_submitted=False,
            is_locked=False
        ).distinct()

        lock_count = 0
        for ngo in ngos_to_lock:
            ngo.is_locked = True
            ngo.save(update_fields=['is_locked'])
            
            # Log the enforcement action in the Audit Service
            AuditService.log_compliance_event(
                ngo=ngo,
                action="INSTITUTIONAL_LOCK",
                reason=f"PoD deadline exceeded (Grace period was: {C.COMPLIANCE['POD_DUE_DAYS']} days)",
                automated=True
            )
            lock_count += 1
            
        return lock_count

    @staticmethod
    @transaction.atomic
    def unlock_after_pod_submission(ngo):
        """
        Evaluates an NGO's lock status following a PoD report submission.
        Reactivates the organization only if all pending compliance requirements are met.
        """
        deadline = timezone.now() - timedelta(days=C.COMPLIANCE['POD_DUE_DAYS'])
        
        # Verify if there are any other campaigns still lacking PoD past their deadline
        has_other_overdue = NGO.objects.filter(
            ngo_id=ngo.ngo_id,
            sponsored_campaigns__status='COMPLETED',
            sponsored_campaigns__end_date__lte=deadline,
            sponsored_campaigns__pod_submitted=False
        ).exists()
        
        if not has_other_overdue:
            ngo.is_locked = False
            ngo.save(update_fields=['is_locked'])
            
            # Log the successful compliance remediation
            AuditService.log_compliance_event(
                ngo=ngo,
                action="INSTITUTIONAL_UNLOCK",
                reason="All pending PoD reports submitted. Compliance restored.",
                automated=True
            )
            return True
            
        return False

class GovernanceService:
    """
    Handles high-level institutional changes and administrative transfers.
    Ensures that NGO ownership and leadership transitions are authorized and audited.
    """
    @staticmethod
    @transaction.atomic
    def update_ngo_admin(ngo, new_admin, updated_by):
        """
        Transfers NGO administrative authority to a new verified user.
        Enforces Superuser or Current Admin authorization.
        """
        # 1. SECURITY & VALIDATION: Authorization Check
        if not updated_by.is_superuser and updated_by != ngo.admin_user:
            raise PermissionDeniedError(
                detail="Unauthorized: Only the current admin or a superuser can transfer governance.",
                code="unauthorized_governance_change"
            )
            
        old_admin = ngo.admin_user

        # 2. Persist Administrative Transition
        new_admin.is_staff = True
        new_admin.ngo = ngo
        new_admin.save()

        ngo.admin_user = new_admin
        ngo.save(update_fields=['admin_user'])

        # 3. CENTRALIZED AUDIT LOGGING
        # Records the governance transfer for forensic transparency and institutional history.
        AuditService.log_action(
            actor=updated_by,
            action_type="GOVERNANCE_TRANSFER",
            table_name="NGO",
            target_id=ngo.ngo_id,
            old_val={"admin": old_admin.full_name, "id": old_admin.user_id},
            new_val={"admin": new_admin.full_name, "id": new_admin.user_id}
        )
        return ngo


class ReputationService:
    """
    SRS Section 5.3: Reputation Management & Fraud Prevention.
    Manages local blacklisting and automated Global Ban enforcement.
    """
    @staticmethod
    @transaction.atomic
    def blacklist_user_locally(reviewer, target_user, reason):
        """
        Registers a local blacklist entry for a user within an NGO's context.
        Triggers a Global Ban if the institutional reporting threshold is reached.
        """
        # 1. Institutional Blacklisting
        NGOBlacklist.objects.get_or_create(
            ngo=reviewer.ngo,
            user=target_user,
            defaults={'reason': reason, 'reviewer': reviewer}
        )

        # Count unique institutional reports against the user
        blacklist_count = NGOBlacklist.objects.filter(user=target_user).count()

        # 2. GLOBAL BAN LOGIC: Automated System Defense
        # If 3 or more independent NGOs blacklist a user, they are banned globally.
        if blacklist_count >= 3:
            target_user.is_banned = True
            target_user.is_active = False
            target_user.save()
            
            # Fayda Privacy: Hash the ID before storing it in the global blacklist
            # This prevents PII (Personally Identifiable Information) exposure in logs.
            f_id = getattr(target_user, 'fayda_id', str(target_user.user_id))
            fayda_hash = hashlib.sha256(f_id.encode()).hexdigest()
            GlobalFaydaBlacklist.objects.get_or_create(fayda_id_hash=fayda_hash)

            # 3. AUTOMATED SECURITY AUDIT
            AuditService.log_action(
                actor=None, # Triggered by System Logic
                action_type="GLOBAL_BAN",
                table_name="USER",
                target_id=target_user.user_id,
                new_val={"reason": "Institutional blacklist threshold reached", "reports": blacklist_count}
            )
            
            # 4. RISK ALERT: Notifies Fraud Detection teams for further investigation
            AuditService.create_risk_alert(
                campaign=None,
                alert_type="USER_FRAUD_BAN",
                risk_level="CRITICAL",
                description=f"Global Ban Enforced: User {target_user.full_name} reported by {blacklist_count} NGOs."
            )
            
        return blacklist_count