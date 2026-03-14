from core.exceptions import IdentityError, ServiceUnavailableError, PermissionDeniedError,ComplianceError
from django.db import transaction
import pyotp
import hashlib
import requests
from audit.services import AuditService
from django.utils import timezone
from django.core.cache import cache
from datetime import timedelta
from core import constants as C
from django.db import IntegrityError
from .models import NGO, NGOStaff, User, Permission, UserPermission,NGOBlacklist, GlobalFaydaBlacklist
from .integration.fayda import FaydaAPI
from .utils import (
    log_identity_audit, 
    set_cached_verification_status, 
    check_fayda_circuit_breaker
)
import logging
logger = logging.getLogger('identity_service')
import random
from django.core.mail import send_mail
from django.conf import settings

class IdentityVerificationService:
    """
    SRS Section 3.4.2.1: Unified Identity Verification.
    Handles Progressive KYC (Level 1 -> Level 2), Email OTP, and Fayda API Integration.
    """
    @staticmethod
    def verify_and_consume_otp(email, code):
        """ኮዱን ያረጋግጣል፣ ካረጋገጠ በኋላ ወዲያውኑ ያጠፋዋል።"""
        cache_key = f"email_otp_{email}"
        cached_otp = cache.get(cache_key)
        
        if cached_otp and str(cached_otp) == str(code):
            cache.delete(cache_key) # ኮዱን 'በላነው' (Single-use)
            return True
        return False
    @staticmethod
    @transaction.atomic
    def register_local_user(user_data):
        email = user_data.get('email')
        phone = user_data.get('phone_number')
        password = user_data.pop('password', None)
        
        # 1. መጀመሪያ ተጠቃሚው መኖሩን እንፈትሻለን
        user = User.objects.filter(email=email).first()
        
        # 2. [Security Check] ተጠቃሚው ካለ እና is_banned=True ከሆነ ወዲያውኑ እናቆማለን
        if user and user.is_banned:
            log_identity_audit(user, "BANNED_REGISTRATION_ATTEMPT", "Banned user tried to re-register.")
            raise IdentityError(
                detail="ይህ አካውንት በህግ ጥሰት ምክንያት የታገደ ነው። አዲስ ምዝገባ አይፈቀድም።", 
                code="account_banned"
            )

        # 3. ተጠቃሚው ካለ ግን ገና ካልጸደቀ (is_active=False) መረጃውን እናድሳለን
        if user:
            if not user.is_active:
                for attr, value in user_data.items():
                    setattr(user, attr, value)
                if password:
                    user.set_password(password)
                user.save()
            else:
                # ቀድሞ Active ሆኖ ካለ (Already Registered)
                raise IdentityError(
                    detail="ይህ ኢሜል ቀድሞ ተመዝግቧል።", 
                    code="email_exists"
                )
        else:
            # 4. ጨርሶ ከሌለ አዲስ እንፈጥራለን
            user = User.objects.create(is_active=False, is_banned=False, **user_data)
            if password:
                user.set_password(password)
            user.save()

        # 5. OTP መላክ
        IdentityVerificationService.send_otp_email(user)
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
            fail_silently=False,
        )
        return True

    @staticmethod
    @transaction.atomic
    def upgrade_to_level_2(user, fayda_id):
        # 1. የ Circuit Breaker
        if not check_fayda_circuit_breaker():
            # ኦዲት፡ አገልግሎቱ ባለመገኘቱ የተቋረጠ ሙከራ
            AuditService.log_action(
                actor=user,
                action_type="VERIFICATION_HALTED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"reason": "Fayda API Circuit OPEN"}
            )
            raise ServiceUnavailableError(
                detail="የፋይዳ ማረጋገጫ አገልግሎት ለጊዜው ስላልተገኘ እባክዎ ቆይተው ይሞክሩ።",
                code="fayda_service_unavailable"
            )

        # 2. የፋይዳ ኢንቴግሬሽን (Calling FaydaAPI)
        fayda_api = FaydaAPI()
        fayda_data = fayda_api.verify_identity(fayda_id)

        if not fayda_data:
            fail_count = cache.get("fayda_failure_count", 0) + 1
            cache.set("fayda_failure_count", fail_count, timeout=C.RESILIENCE['RETRY_DELAY_SEC'])
            
            # ኦዲት፡ ዳታ ባለመገኘቱ የከሸፈ ሙከራ
            AuditService.log_action(
                actor=user,
                action_type="IDENTITY_UPGRADE_FAILED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"reason": "Fayda ID not found/API timeout"}
            )
            raise IdentityError(detail="የፋይዳ መረጃ አልተገኘም ወይም ሲስተሙ ምላሽ አልሰጠም።")

        # 3. Name Consistency Check
        if not IdentityVerificationService._is_name_compatible(user.full_name, fayda_data['full_name']):
             # ኦዲት፡ የስም አለመመሳሰል (Fraud Risk ሊሆን ይችላል)
             AuditService.log_action(
                actor=user,
                action_type="VERIFICATION_REJECTED",
                table_name="USER",
                target_id=user.user_id,
                old_val={"input_name": user.full_name},
                new_val={"legal_name": fayda_data['full_name'], "reason": "Name mismatch"}
             )
             raise IdentityError(detail="በመታወቂያዎ ላይ ያለው ስም በሲስተሙ ካለው ስም ጋር አይዛመድም።")

        try:
            # 4. መረጃውን በዳታቤዝ ውስጥ ማዘመን
            user.fayda_id = fayda_id
            user.fayda_status = True
            user.trust_level = C.TRUST_LEVELS['VERIFIED']
            user.full_name = fayda_data['full_name'] 
            user.save(update_fields=['fayda_id', 'fayda_status', 'trust_level', 'full_name'])

            # 5. ካች ማጽዳት
            set_cached_verification_status(user.user_id, "VERIFIED")
            cache.delete("fayda_failure_count")

            # 6. ስኬታማ ኦዲት (Success Log)
            AuditService.log_action(
                actor=user,
                action_type="IDENTITY_UPGRADE_SUCCESS",
                table_name="USER",
                target_id=user.user_id,
                new_val={"trust_level": "LEVEL_2", "method": "FAYDA_API"}
            )
            return user, "Success"

        except IntegrityError:
            # ኦዲት፡ የተደገመ የፋይዳ መታወቂያ ሙከራ (Critical Risk)
            AuditService.log_action(
                actor=user,
                action_type="IDENTITY_UPGRADE_FAILED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"reason": "Duplicate Fayda ID Attempt", "fayda_id_hidden": "****"}
            )
            raise IdentityError(detail="ይህ የፋይዳ መታወቂያ ቁጥር በሌላ ተጠቃሚ ቀድሞ ተመዝግቧል።")
    @staticmethod
    def _is_name_compatible(current_name, legal_name):
        """
        ስማቸው መመሳሰሉን ያረጋግጣል። 
        ባዶ ቦታዎችንና ካፒታል ሌተሮችን ችላ በማለት የመጀመሪያዎቹን 3 ፊደላት ያነጻጽራል።
        """
        if not current_name or not legal_name:
            return False
            
        clean_current = current_name.strip().lower()
        clean_legal = legal_name.strip().lower()
        
        # ቢያንስ የመጀመሪያዎቹ 3 ፊደላት መመሳሰል አለባቸው
        return clean_legal.startswith(clean_current[:3])
class SocialAuthService:
    """Handles Chapter 2.1: Password-less Social Authentication with Conflict Resolution."""

    @staticmethod
    def verify_social_token(provider, token):
        """ከ Frontend የመጣውን ኮድ ከ Google/FB ጋር ያረጋግጣል።"""
        try:
            if provider == 'google':
                response = requests.get(f"https://oauth2.googleapis.com/tokeninfo?id_token={token}", timeout=5)
                if response.status_code == 200:
                    data = response.json()
                    return {'social_id': data['sub'], 'email': data.get('email'), 'full_name': data.get('name')}
            
            elif provider == 'facebook':
                response = requests.get(f"https://graph.facebook.com/me?fields=id,name,email&access_token={token}", timeout=5)
                if response.status_code == 200:
                    data = response.json()
                    return {'social_id': data['id'], 'email': data.get('email'), 'full_name': data.get('name')}
        except Exception as e:
            logger.error(f"Social Verification Error: {str(e)}")
        return None
    @staticmethod
    @transaction.atomic
    def register_or_login_social(provider, token):
        profile_data = SocialAuthService.verify_social_token(provider, token)
        if not profile_data:
            raise IdentityError(detail="የሶሻል ማረጋገጫው አልተሳካም።", code="invalid_social_token")

        social_id = profile_data.get('social_id')
        email = profile_data.get('email')
        full_name = profile_data.get('full_name') or f"{provider}_user_{social_id[:8]}"

        # 1. Email Placeholder Logic
        is_profile_complete = True
        if not email:
            email = f"{social_id}@{provider}.temporary"
            is_profile_complete = False 

        # 2. Lookup existing user
        user = User.objects.filter(social_id=social_id, auth_provider=provider).first()
        if not user and is_profile_complete:
            user = User.objects.filter(email=email).first()

        # 3. Security Check
        if user and user.is_banned:
            # ለታገደ ተጠቃሚ የኦዲት ሙከራ መመዝገብ ትችላለህ
            AuditService.log_action(
                actor=None, # ተጠቃሚው ገና ሎጊን ስላላደረገ
                action_type="BANNED_SOCIAL_LOGIN_ATTEMPT",
                table_name="USER",
                new_val={"email": email, "provider": provider}
            )
            raise IdentityError(detail="ይህ አካውንት የታገደ ነው።", code="account_banned")

        action = "SOCIAL_LOGIN" # default ድርጊት
        
        if user:
            # 4. Linking Logic
            if not user.social_id:
                user.social_id = social_id
                user.auth_provider = provider
                user.save()
                action = "SOCIAL_ACCOUNT_LINKING"
        else:
            # 5. Create New User
            user = User.objects.create(
                full_name=full_name,
                email=email,
                social_id=social_id,
                auth_provider=provider,
                is_active=True,
                is_profile_complete=is_profile_complete
            )
            user.set_unusable_password()
            user.save()
            action = "SOCIAL_REGISTRATION"

        # 6. CENTRALIZED AUDIT LOGGING (ከመመለሱ በፊት)
        AuditService.log_action(
            actor=user,
            action_type=action,
            table_name="USER",
            target_id=user.user_id,
            new_val={
                "provider": provider, 
                "email": user.email,
                "is_new_user": action == "SOCIAL_REGISTRATION"
            }
        )

        return user
   

class ProfileService:
    """Handles User-driven security settings with Staff Policy Enforcement."""
    @staticmethod
    def verify_mfa_code(user, code):
        if not code:
            return False

        if user.mfa_type == 'TOTP':
            totp = pyotp.totp.TOTP(user.mfa_secret)
            return totp.verify(code)
            
        elif user.mfa_type == 'EMAIL':
            # ማእከላዊውን ሰርቪስ በመጥራት ኮዱን እናረጋግጣለን (በዚያውም ይጠፋል)
            return IdentityVerificationService.verify_and_consume_otp(user.email, code)
            
        return False
    @staticmethod
    @transaction.atomic
    def toggle_mfa(user, enable=True, mfa_type='EMAIL', verification_code=None):
        # 1. Staff Policy Check & Risk Alert
        if not enable and user.is_staff:
            # ሰራተኛው MFA ለማጥፋት መሞከሩን ለሪስክ ቲም እናሳውቃለን
            AuditService.create_risk_alert(
                campaign=None,
                alert_type="MFA_POLICY_VIOLATION_ATTEMPT",
                risk_level="MEDIUM",
                description=f"NGO Staff {user.full_name} attempted to disable MFA."
            )
            raise IdentityError(detail="የ NGO ሰራተኞች MFA ማጥፋት አይችሉም።", code="mfa_policy_violation")

        # 2. Challenge Phase (Verification Code መላክ)
        if not verification_code:
            IdentityVerificationService.send_otp_email(user)
            message = "MFA ለመቀየር/ለማንቀሳቀስ መጀመሪያ ወደ ኢሜልዎ የተላከውን ኮድ ያስገቡ።"
            raise IdentityError(detail=message, code="verification_required")

        # 3. Code Validation
        if not ProfileService.verify_mfa_code(user, verification_code):
            raise IdentityError(detail="የማረጋገጫ ኮዱ ስህተት ነው።", code="invalid_verification_code")

        # 4. Apply Changes
        if enable:
            user.mfa_type = mfa_type
            if mfa_type == 'TOTP' and not user.mfa_secret:
                user.mfa_secret = pyotp.random_base32()
            user.save(update_fields=['mfa_type', 'mfa_secret'])
            return user
        else:
            # MFA ሲጠፋ ኦዲት እንመዘግባለን
            user.mfa_enabled = False
            user.save(update_fields=['mfa_enabled'])
            
            AuditService.log_action(
                actor=user,
                action_type="MFA_DISABLED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"reason": "User Request"}
            )
            return user
    
    

    @staticmethod
    @transaction.atomic
    def confirm_and_enable_mfa(user, code):
        """MFAን በይፋ 'True' የሚያደርግ እና ኦዲት የሚመዘግብ።"""
        is_valid = ProfileService.verify_mfa_code(user, code)
        
        if is_valid:
            user.mfa_enabled = True 
            user.save(update_fields=['mfa_enabled'])

            # ስኬታማ የኦዲት መዝገብ
            AuditService.log_action(
                actor=user,
                action_type="MFA_ENABLED",
                table_name="USER",
                target_id=user.user_id,
                new_val={"mfa_type": user.mfa_type}
            )
            return True, "MFA በትክክል በርቷል።"
        
        return False, "የተሳሳተ ኮድ፣ እባክዎ እንደገና ይሞክሩ።"

    @staticmethod
    def get_totp_uri(user):
        """ለ Google Authenticator አፕሊኬሽን ስካን የሚደረግ URI ያመነጫል"""
        if not user.mfa_secret:
            return None
        # ይህ URI ለ Frontend ተልኮ ወደ QR Code ይቀየራል
        return pyotp.totp.TOTP(user.mfa_secret).provisioning_uri(
            name=user.email, 
            issuer_name="EthioTrust"
        )



class NGOService:
    """
    Institutional Onboarding & Governance Service (SRS Section 3.4.2.2).
    handles the creation and initial configuration of NGO entities.
    """

    @staticmethod
    @transaction.atomic
    def onboard_ngo(onboarded_by, ngo_data):
        # 1. SECURITY: ስልጣን ፍተሻ (Superuser ብቻ NGO መመዝገብ ይችላል)
        if not onboarded_by.is_superuser:
            raise PermissionDeniedError(
                detail="NGO ለመመዝገብ የሲስተም አስተዳዳሪ (Superuser) መሆን አለብዎት።",
                code="insufficient_privileges"
            )

        # 2. Extract Admin User and Relations
        admin_user = ngo_data.pop('admin_user')
        supported_sectors = ngo_data.pop('supported_sectors', [])

        # 3. IDENTITY VALIDATION (Security & Conflict Check)
        # ህግ 1: የ NGO አድሚን መሆን የሚችለው በፋይዳ የተረጋገጠ ሰው ብቻ ነው (Level 2)
        if admin_user.trust_level < C.TRUST_LEVELS['VERIFIED']:
            raise IdentityError(
                detail=f"የ NGO አስተዳዳሪ {admin_user.full_name} መጀመሪያ በፋይዳ መታወቂያ መረጋገጥ አለበት።",
                code="admin_not_verified"
            )
        
        # ህግ 2: አድሚኑ ቀድሞውኑ የሌላ ድርጅት አባል መሆን የለበትም (Multi-tenant isolation)
        if admin_user.ngo is not None:
            raise ComplianceError(
                detail=f"{admin_user.full_name} ቀድሞውኑ የሌላ NGO አባል ነው።",
                code="user_already_affiliated"
            )

        # 4. NGO Creation Logic
        ngo_data['activated_at'] = timezone.now()
        ngo_data['onboarded_by'] = onboarded_by
        ngo_data['admin_user'] = admin_user
        
        ngo = NGO.objects.create(**ngo_data)
        
        if supported_sectors:
            ngo.supported_sectors.set(supported_sectors)

        # 5. SECURITY ENFORCEMENT (SRS 5.1.1)
        # አድሚኑን ከ NGOው ጋር ማያያዝ እና MFA ማስገደድ
        admin_user.ngo = ngo           
        admin_user.is_staff = True     
        admin_user.mfa_enabled = True  
        admin_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 6. ASSIGN ROLE IN NGO_STAFF (The Institutional Link)
        NGOStaff.objects.get_or_create(
            ngo=ngo,
            user=admin_user,
            defaults={
                'staff_role': C.ROLES['REVIEWER'],
                'can_approve': True,
                'onboarded_by': onboarded_by
            }
        )

        # 7. CENTRALIZED AUDIT LOGGING (አዲሱ ምዝገባ)
        # ይህ መዝገብ ለፎረንሲክ እና ለህግ ኦዲት በ AUDIT_LOG ሰንጠረዥ ይቀመጣል
        AuditService.log_action(
            actor=onboarded_by,
            action_type="NGO_ACTIVATION",
            table_name="NGO",
            target_id=ngo.ngo_id,
            new_val={
                "ngo_name": ngo.ngo_name,
                "admin_user": admin_user.full_name,
                "admin_id": admin_user.user_id,
                "license": ngo.license_number,
                "chapa_subaccount": ngo.chapa_subaccount_id
            }
        )
        
        return ngo

class StaffService:
    """
    SRS Section 3.4.2.3: NGO Workforce Management.
    Handles recruitment, status updates, and offboarding.
    """

    @staticmethod
    @transaction.atomic
    def add_staff(admin_user, target_user, staff_data):
        """
        ሰራተኛን የመቅጠር ሎጂክ - ሪፖርት ለኦዲት ሞጁል ይላካል።
        """
        role = staff_data.get('staff_role')
        requested_approve = staff_data.get('can_approve', False)

        # 1. Multi-tenant Verification (Security Check)
        if target_user.ngo and target_user.ngo != admin_user.ngo:
            raise ComplianceError(
                detail=f"ይህ ተጠቃሚ ቀድሞውኑ የ {target_user.ngo.ngo_name} አባል ነው።",
                code="tenant_conflict"
            )

        # 2. የቢዝነስ ህግ ማስከበር (Single Source of Truth)
        final_approval_power = requested_approve if role == C.ROLES['REVIEWER'] else False

        # 3. Update User Identity
        target_user.ngo = admin_user.ngo
        target_user.is_staff = True
        target_user.mfa_enabled = True  # Security Enforcement (SRS 5.1.1)
        target_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 4. Create the NGOStaff record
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
        የሰራተኛን ስራ የማቆም (Deactivation) ሎጂክ።
        """
        if admin_user.ngo != staff_instance.ngo:
            raise PermissionDeniedError(detail="የሌላ NGO ሰራተኛን ስታተስ መቀየር አይችሉም።")

        staff_instance.is_active = is_active
        staff_instance.save(update_fields=['is_active'])

        user = staff_instance.user
        if not is_active:
            user.is_staff = False
            user.save(update_fields=['is_staff'])
            
            # ኦዲት መዝገብ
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
        ሰራተኛውን ከድርጅቱ ሙሉ በሙሉ ነጥሎ ወደ ተራ ተጠቃሚ የመመለስ ሎጂክ።
        """
        if admin_user.ngo != staff_instance.ngo:
            raise PermissionDeniedError(detail="የሌላ NGO ሰራተኛን ስልጣን ማንሳት አይችሉም።")

        target_user = staff_instance.user
        old_role = staff_instance.staff_role
        
        # 1. ስልጣን ማንሳት
        target_user.is_staff = False
        target_user.ngo = None 
        target_user.save(update_fields=['is_staff', 'ngo'])

        # 2. Identity Clean-up (Permissions ማጽዳት)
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
    Handles granular authority assignment within the platform.
    """
    @staticmethod
    @transaction.atomic
    def grant_permission(granted_by, target_user, permission_name):
        try:
            # 1. ፈቃዱ በሲስተሙ ውስጥ መኖሩን ማረጋገጥ
            permission = Permission.objects.get(permission_name=permission_name)

            # 2. SECURITY: Tenant Isolation Check (የሌላ NGO ሰራተኛን መሾም አይቻልም)
            if not granted_by.is_superuser:
                if granted_by.ngo != target_user.ngo:
                    raise PermissionDeniedError(
                        detail="የሌላ NGO አባልን ፈቃድ ማስተዳደር አይቻልም።",
                        code="tenant_isolation_breach"
                    )

            # 3. SECURITY: Prevent Self-Authorization (ራሱን በራሱ እንዳይሾም)
            if granted_by == target_user:
                raise PermissionDeniedError(
                    detail="አስተዳዳሪዎች ለራሳቸው ተጨማሪ ፈቃድ መስጠት አይችሉም።",
                    code="self_authorization_denied"
                )

            # 4. ASSIGNMENT: ፈቃዱን መስጠት (ከሌለ ብቻ)
            user_perm, created = UserPermission.objects.get_or_create(
                user=target_user, 
                permission=permission, 
                defaults={'granted_by': granted_by}
            )

            if not created: 
                raise ComplianceError(
                    detail="ተጠቃሚው ይህ ፈቃድ ቀድሞውኑ አለው።",
                    code="duplicate_permission"
                )
            
            # 5. CENTRALIZED AUDIT LOGGING (የድሮውን log_identity_audit ተክተናል)
            # ማን ለማን ምን አይነት ስልጣን እንደሰጠ በ AUDIT_LOG ላይ በቋሚነት ይሰፍራል
            AuditService.log_action(
                actor=granted_by,
                action_type="PERMISSION_GRANT",
                table_name="USER_PERMISSIONS",
                target_id=user_perm.id if hasattr(user_perm, 'id') else None,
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
                detail=f"የፈቃድ አይነት '{permission_name}' በሲስተሙ ውስጥ የለም።",
                code="permission_not_found"
            )


class ComplianceService:
    """
    SRS Section 3.6.3: The 'Midnight Policeman' Hard-Lock Logic.
    """
    @staticmethod
    @transaction.atomic
    def run_daily_lock_check():
        deadline = timezone.now() - timedelta(days=C.COMPLIANCE['POD_DUE_DAYS'])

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
            
            # ወደ Audit ሰርቪስ እንልካለን
            AuditService.log_compliance_event(
                ngo=ngo,
                action="INSTITUTIONAL_LOCK",
                reason=f"PoD deadline exceeded (Deadline was: {deadline.date()})",
                automated=True
            )
            lock_count += 1
            
        return lock_count

    @staticmethod
    @transaction.atomic
    def unlock_after_pod_submission(ngo):
        """
        NGOው ሪፖርት ሲጭን የሚጠራ። 
        ሁሉንም የጨረሰ ከሆነ እገዳው ይነሳል።
        """
        deadline = timezone.now() - timedelta(days=C.COMPLIANCE['POD_DUE_DAYS'])
        
        has_other_overdue = NGO.objects.filter(
            ngo_id=ngo.ngo_id,
            sponsored_campaigns__status='COMPLETED',
            sponsored_campaigns__end_date__lte=deadline,
            sponsored_campaigns__pod_submitted=False
        ).exists()
        
        if not has_other_overdue:
            ngo.is_locked = False
            ngo.save(update_fields=['is_locked'])
            
            # እዚህ ጋር ወደ AuditService ቀይረነዋል
            AuditService.log_compliance_event(
                ngo=ngo,
                action="INSTITUTIONAL_UNLOCK",
                reason="All pending PoD reports submitted.",
                automated=True
            )
            return True
        return False


class GovernanceService:
    @staticmethod
    @transaction.atomic
    def update_ngo_admin(ngo, new_admin, updated_by):
        # 1. SECURITY & VALIDATION (ቀድሞ የነበረው ሎጂክ)
        if not updated_by.is_superuser and updated_by != ngo.admin_user:
            raise PermissionError("Unauthorized governance change.")
            
        old_admin = ngo.admin_user

        # 2. ትክክለኛውን ለውጥ ማድረግ
        new_admin.is_staff = True
        new_admin.ngo = ngo
        new_admin.save()

        ngo.admin_user = new_admin
        ngo.save(update_fields=['admin_user'])

        # 3. ኦዲት መመዝገብ (ወደ AUDIT_LOG ሰንጠረዥ)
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
    @staticmethod
    @transaction.atomic
    def blacklist_user_locally(reviewer, target_user, reason):
        # 1. በ NGO ደረጃ ብላክሊስት ማድረግ
        NGOBlacklist.objects.get_or_create(
            ngo=reviewer.ngo,
            user=target_user,
            defaults={'reason': reason, 'reviewer': reviewer}
        )

        blacklist_count = NGOBlacklist.objects.filter(user=target_user).count()

        # 2. GLOBAL BAN LOGIC (3 እና ከዚያ በላይ NGOዎች ካገዱት)
        if blacklist_count >= 3:
            target_user.is_banned = True
            target_user.is_active = False
            target_user.save()
            
            # Fayda Hashing
            f_id = getattr(target_user, 'fayda_id', str(target_user.user_id))
            fayda_hash = hashlib.sha256(f_id.encode()).hexdigest()
            GlobalFaydaBlacklist.objects.get_or_create(fayda_id_hash=fayda_hash)

            # --- ለኦዲት እና ለሴኩሪቲ ማንቂያ መላክ ---
            AuditService.log_action(
                actor=None, # System Automated
                action_type="GLOBAL_BAN",
                table_name="USER",
                target_id=target_user.user_id,
                new_val={"reason": "Threshold reached", "reports": blacklist_count}
            )
            
            # ለ Fraud Detection Team ማንቂያ መፍጠር
            AuditService.create_risk_alert(
                campaign=None,
                alert_type="USER_FRAUD_BAN",
                risk_level="CRITICAL",
                description=f"User {target_user.full_name} banned after {blacklist_count} reports."
            )
            
        return blacklist_count