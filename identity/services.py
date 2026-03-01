from core.exceptions import IdentityError, ServiceUnavailableError, PermissionDeniedError,ComplianceError
from django.db import transaction
import pyotp
import requests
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
            fail_silently=True,
        )
        return True



    @staticmethod
    def can_create_campaign(user):
        if user.trust_level < C.TRUST_LEVELS['VERIFIED']:
            raise IdentityError(
                detail="ካምፔይን ለመክፈት የደረጃ 2 (Fayda) ማረጋገጫ ያስፈልጋል።",
                code="campaign_creation_restricted"
                )
        return True, "Allowed"

    @staticmethod
    @transaction.atomic
    def upgrade_to_level_2(user, fayda_id):
        # 1. የ Circuit Breaker (እንደነበረው)
        if not check_fayda_circuit_breaker():
            log_identity_audit(user, "VERIFICATION_FAILED", "Fayda API Circuit OPEN.")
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
            raise IdentityError(
                detail="የፋይዳ መረጃ አልተገኘም ወይም ሲስተሙ ምላሽ አልሰጠም።",
                code="fayda_verification_failed"
            )

        # 3. Name Consistency Check
        # ተጠቃሚው መጀመሪያ ያስመዘገበው ስም (user.full_name) ከፋይዳው ጋር መመሳሰሉን እናያለን
        if not IdentityVerificationService._is_name_compatible(user.full_name, fayda_data['full_name']):
             log_identity_audit(user, "VERIFICATION_FAILED", f"Name mismatch: {user.full_name} vs {fayda_data['full_name']}")
             raise IdentityError(
                 detail="በመታወቂያዎ ላይ ያለው ስም በሲስተሙ ካለው ስም ጋር አይዛመድም።",
                 code="legal_name_mismatch"
             )

        try:
            # 4. መረጃውን በዳታቤዝ ውስጥ ማዘመን (Update User)
            user.fayda_id = fayda_id  # <--- አዲሱን ፊልድ እዚህ ጋር እንመዘግባለን
            user.fayda_status = True
            user.trust_level = C.TRUST_LEVELS['VERIFIED']
            
            # ስሙን ወደ ፋይዳው 'Official' ስም እናሳድገዋለን
            user.full_name = fayda_data['full_name'] 
            
            # 'fayda_id' በ update_fields ውስጥ መካተቱን እርግጠኛ ሁን
            user.save(update_fields=['fayda_id', 'fayda_status', 'trust_level', 'full_name'])

            # 5. ካች ማጽዳት (እንደነበረው)
            set_cached_verification_status(user.user_id, "VERIFIED")
            cache.delete("fayda_failure_count")

            log_identity_audit(user, "TRUST_UPGRADE", f"Verified via Fayda. ID: {fayda_id}")
            return user, "Success"

        except IntegrityError:
            # በሞዴሉ ላይ unique=True ስላደረግነው ሌላ ሰው በዚህ ID ተመዝግቦ ከሆነ እዚህ ይያዛል
            log_identity_audit(user, "VERIFICATION_FAILED", f"Duplicate Fayda ID: {fayda_id}")
            raise IdentityError(
                detail="ይህ የፋይዳ መታወቂያ ቁጥር በሌላ ተጠቃሚ ቀድሞ ተመዝግቧል።",
                code="duplicate_fayda_id"
            )
        except Exception as e:
            logger.error(f"Internal Database Error during Fayda upgrade: {str(e)}")
            raise IdentityError(detail="መረጃውን ለማዘመን ስህተት ገጥሟል።")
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
        full_name = profile_data.get('full_name') or "Social User"

        # 1. መጀመሪያ በሶሻል መታወቂያው ወይም በኢሜሉ ተጠቃሚውን መፈለግ
        user = User.objects.filter(social_id=social_id, auth_provider=provider).first()

        if not user and email:
            user = User.objects.filter(email=email).first()

        # 2. --- FIXED: SECURITY CHECK (BAN STATUS) ---
        if user and user.is_banned:
            log_identity_audit(user, "BANNED_SOCIAL_LOGIN_ATTEMPT", f"Banned user tried to login via {provider}")
            raise IdentityError(
                detail="ይህ አካውንት በህግ ጥሰት ምክንያት የታገደ ነው።", 
                code="account_banned"
            )

        # 3. አካውንት የማገናኘት ስራ (Linking Logic)
        if user:
            if not user.social_id: # በኢሜል ተገኝቶ ሶሻል አይዲው ካልተመዘገበ
                user.social_id = social_id
                user.auth_provider = provider
                # --- FIXED: SOCIAL ተጠቃሚ ወዲያውኑ Active መሆን አለበት ---
                user.is_active = True 
                user.save(update_fields=['social_id', 'auth_provider', 'is_active'])
                log_identity_audit(user, "SOCIAL_LINKING", f"Linked {provider} to existing account.")
        else:
            # 4. --- FIXED: አዲስ ተጠቃሚ በሶሻል ሲመጣ ---
            user = User.objects.create(
                full_name=full_name,
                email=email,
                social_id=social_id,
                auth_provider=provider,
                is_active=True, # ሶሻል ስለሆነ OTP አያስፈልገውም
                is_banned=False,
                trust_level=C.TRUST_LEVELS['BASIC']
            )
            user.set_unusable_password() 
            user.save()
            log_identity_audit(user, "SOCIAL_REGISTRATION", f"User joined via {provider}.")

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
        """
        1. ለመጀመሪያ ጊዜ ለማብራት -> በሪጅስትሬሽን ኢሜል ያረጋግጣል።
        2. በርቶ ባለበት ለመቀየር/ለማጥፋት -> አሁን ባለው MFA ያረጋግጣል።
        """
        # 1. Staff Policy Check
        if not enable and user.is_staff:
            raise IdentityError(detail="የ NGO ሰራተኞች MFA ማጥፋት አይችሉም።", code="mfa_policy_violation")

        # 2. Verification Logic (Challenge Phase)
        if not verification_code:
            if user.mfa_enabled:
                if user.mfa_type == 'EMAIL':
                    IdentityVerificationService.send_otp_email(user)
                message = f"MFAን ለመቀየር/ለማጥፋት አሁን የሚጠቀሙበትን {user.mfa_type} ኮድ ያስገቡ።"
            else:
                # ለመጀመሪያ ጊዜ ሲያበራ ሁልጊዜ ወደ መዝገብ ኢሜሉ ይላካል
                IdentityVerificationService.send_otp_email(user)
                message = "MFA ለማንቀሳቀስ መጀመሪያ ወደ መዝገብ ኢሜልዎ የተላከውን ኮድ ያስገቡ።"
            
            # እዚህ ጋር IdentityError መጠቀሙ ለ ViewSet ግልጽ ያደርገዋል
            raise IdentityError(detail=message, code="verification_required")

        # 3. Verification Verification (Checking the Challenge)
        if not ProfileService.verify_mfa_code(user, verification_code):
            raise IdentityError(detail="የማረጋገጫ ኮዱ ስህተት ነው።", code="invalid_verification_code")

        # 4. Execution (Apply the change)
        if enable:
            user.mfa_type = mfa_type
            if mfa_type == 'TOTP' and not user.mfa_secret:
                user.mfa_secret = pyotp.random_base32()
            
            # mfa_enabled ገና False ነው (confirm_mfa_setup እስኪጠራ)
            user.save(update_fields=['mfa_type', 'mfa_secret'])
            return user
        else:
            # ለማጥፋት ከሆነ ወዲያውኑ mfa_enabled ይጠፋል
            user.mfa_enabled = False
            user.save(update_fields=['mfa_enabled'])
            return user
    
    

    @staticmethod
    @transaction.atomic
    def confirm_and_enable_mfa(user, code):
        """
        አንተ የፈለግከው ዋናው ሎጂክ፡
        የቀረበው ኮድ ትክክል ከሆነ ብቻ MFAን በይፋ 'True' ያደርጋል።
        """
        # 1. መጀመሪያ ኮዱን ቼክ እናደርጋለን
        is_valid = ProfileService.verify_mfa_code(user, code)
        
        if is_valid:
            # 2. ኮዱ ልክ ከሆነ ብቻ እዚህ ጋር እናበራዋለን!
            user.mfa_enabled = True 
            user.save(update_fields=['mfa_enabled'])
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
    """

    @staticmethod
    @transaction.atomic
    def onboard_ngo(onboarded_by, ngo_data):
        # 1. መጀመሪያ ያስመዘገበው ሰው (Superuser) ስልጣን እንዳለው ቼክ እናደርጋለን
        if not onboarded_by.is_superuser:
            raise PermissionDeniedError(
                detail="NGO ለመመዝገብ የሲስተም አስተዳዳሪ (Superuser) መሆን አለብዎት።",
                code="insufficient_privileges"
            )

        # 2. Extract Admin User
        admin_user = ngo_data.pop('admin_user')
        supported_sectors = ngo_data.pop('supported_sectors', [])

        # 3. የሴኩሪቲ ፍተሻ (Identity & Conflict Check)
        # ህግ 1: የ NGO አድሚን መሆን የሚችለው በፋይዳ የተረጋገጠ ሰው ብቻ ነው
        if admin_user.trust_level < C.TRUST_LEVELS['VERIFIED']:
            raise IdentityError(
                detail=f"የ NGO አስተዳዳሪ {admin_user.full_name} መጀመሪያ በፋይዳ መታወቂያ መረጋገጥ አለበት።",
                code="admin_not_verified"
            )
        
        # ህግ 2: አድሚኑ ቀድሞውኑ የሌላ ድርጅት አባል መሆን የለበትም
        if admin_user.ngo is not None:
            raise ComplianceError(
                detail=f"{admin_user.full_name} ቀድሞውኑ የሌላ NGO አባል ነው።",
                code="user_already_affiliated"
            )

        # 4. NGO መፍጠር
        ngo_data['activated_at'] = timezone.now()
        ngo_data['onboarded_by'] = onboarded_by
        ngo_data['admin_user'] = admin_user
        
        ngo = NGO.objects.create(**ngo_data)
        
        if supported_sectors:
            ngo.supported_sectors.set(supported_sectors)

        # 5. Security Enforcement (SRS 5.1.1)
        admin_user.ngo = ngo           
        admin_user.is_staff = True     
        admin_user.mfa_enabled = True  # High-privilege accounts MUST maintain MFA
        admin_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 6. Assign Role in NGO_STAFF
        NGOStaff.objects.get_or_create(
            ngo=ngo,
            user=admin_user,
            defaults={
                'staff_role': C.ROLES['REVIEWER'],
                'can_approve': True,
                'onboarded_by': onboarded_by
            }
        )

        log_identity_audit(
            onboarded_by, 
            "NGO_ONBOARDING", 
            f"Institutional activation finalized for '{ngo.ngo_name}'."
        )
        
        return ngo
class StaffService:
    """
    SRS Section 3.4.2.3: NGO Workforce Management.
    """

   
    @staticmethod
    @transaction.atomic
    def add_staff(admin_user, target_user, staff_data):
        """
        Finalized Recruitment Logic for EthioTrust.
        'staff_data' contains validated fields from the serializer.
        """
        # 1. ዳታውን ከ staff_data እናውጣ
        role = staff_data.get('staff_role')
        requested_approve = staff_data.get('can_approve', False)

        # 2. Multi-tenant Verification (Security Check)
        if target_user.ngo and target_user.ngo != admin_user.ngo:
            raise ComplianceError(
                detail=f"ይህ ተጠቃሚ ቀድሞውኑ የ {target_user.ngo.ngo_name} አባል ነው።",
                code="tenant_conflict"
            )

        # 3. የቢዝነስ ህግ ማስከበር (Single Source of Truth)
        # Reviewer ካልሆነ በስተቀር የማጽደቅ ስልጣን (can_approve) አንሰጥም
        final_approval_power = requested_approve if role == C.ROLES['REVIEWER'] else False

        # 4. Update User Identity
        target_user.ngo = admin_user.ngo
        target_user.is_staff = True
        target_user.mfa_enabled = True  # Security Enforcement (SRS 5.1.1)
        target_user.save(update_fields=['ngo', 'is_staff', 'mfa_enabled'])

        # 5. Create the NGOStaff record
        staff = NGOStaff.objects.create(
            ngo=admin_user.ngo,
            user=target_user,
            staff_role=role,
            can_approve=final_approval_power,
            onboarded_by=admin_user
        )

        return staff

        # 5. Professional Email Notification
        send_mail(
            subject="EthioTrust - NGO Staff Assignment",
            message=(f"Hello {target_user.full_name},\n\n"
                     f"You have been successfully onboarded as a {role} for {admin_user.ngo.ngo_name}."),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[target_user.email],
            fail_silently=True,
        )

        log_identity_audit(admin_user, "STAFF_RECRUITMENT", f"Assigned {role} to {target_user.full_name}")
        
        # ስኬታማ ከሆነ ኦብጀክቱን ብቻ ይመልሳል
        return staff

    @staticmethod
    @transaction.atomic
    def update_staff_status(admin_user, staff_instance, is_active):
        """
        Handles staff deactivation (UC-02).
        """
        # Security Check: የሌላን NGO ሰራተኛ ለመንካት ሲሞከር (Tenant mismatch)
        if admin_user.ngo != staff_instance.ngo:
            raise PermissionDeniedError(
                detail="የሌላ NGO ሰራተኛን ስታተስ መቀየር አይችሉም።",
                code="tenant_access_denied"
            )

        staff_instance.is_active = is_active
        staff_instance.save(update_fields=['is_active'])

        if not is_active:
            user = staff_instance.user
            user.is_staff = False
            user.save(update_fields=['is_staff'])
            log_identity_audit(admin_user, "STAFF_DEACTIVATION", f"Access revoked for {user.full_name}")
        
        return True
    @staticmethod
    @transaction.atomic
    def demote_to_normal_user(admin_user, staff_instance):
        """
        ሰራተኛውን ከድርጅቱ ሙሉ በሙሉ ነጥሎ ወደ ተራ ተጠቃሚ (Normal User) የመመለስ ሎጂክ።
        ይህ የሚጠራው በ NGOStaffViewSet perform_destroy() ላይ ነው።
        """
        # 1. Security Check: የሌላን NGO ሰራተኛ መንካት አይቻልም
        if admin_user.ngo != staff_instance.ngo:
            raise PermissionDeniedError(
                detail="የሌላ NGO ሰራተኛን ስልጣን ማንሳት አይችሉም።",
                code="tenant_access_denied"
            )

        target_user = staff_instance.user
        
        # 2. ስልጣን ማንሳት (Strip NGO privileges)
        target_user.is_staff = False
        target_user.ngo = None  # ከNGOው ጋር ያለውን ህጋዊ ትስስር ማቋረጥ
        # MFA እንዲጠፋ አንፈልግም (ለደህንነት ሲባል ቢቆይ ይመረጣል)
        target_user.save(update_fields=['is_staff', 'ngo'])

        # 3. ልዩ የPBAC ስልጣኖች ካሉት እነሱንም ማጽዳት (Identity Clean-up)
        # በ UserPermission ሰንጠረዥ ላይ ያሉትን የዚህን ተጠቃሚ ፈቃዶች እናጠፋለን
        from .models import UserPermission
        UserPermission.objects.filter(user=target_user).delete()

        # 4. ኦዲት መዝገብ (Compliance Audit)
        log_identity_audit(
            admin_user, 
            "STAFF_REMOVAL", 
            f"User {target_user.full_name} was removed from {admin_user.ngo.ngo_name} and reverted to Normal User."
        )
        
        return True

class PermissionService:
    """
    SRS Section 3.4.2.5: PBAC (Permission-Based Access Control).
    """
    @staticmethod
    @transaction.atomic
    def grant_permission(granted_by, target_user, permission_name):
        try:
            permission = Permission.objects.get(permission_name=permission_name)

            # 1. SECURITY: Tenant Isolation Check
            if not granted_by.is_superuser:
                if granted_by.ngo != target_user.ngo:
                    raise PermissionDeniedError(
                        detail="የሌላ NGO አባልን ፈቃድ ማስተዳደር አይቻልም።",
                        code="tenant_isolation_breach"
                    )

            # 2. SECURITY: Prevent Self-Authorization (ራሱን እንዳይሾም)
            if granted_by == target_user:
                raise PermissionDeniedError(
                    detail="አስተዳዳሪዎች ለራሳቸው ፈቃድ መስጠት አይችሉም።",
                    code="self_authorization_denied"
                )

            # 3. ASSIGNMENT: Prevent Duplicates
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
            
            log_identity_audit(granted_by, "PERMISSION_GRANT", f"'{permission_name}' granted to {target_user.full_name}.")
            return True

        except Permission.DoesNotExist:
            raise ComplianceError(
                detail=f"የፈቃድ አይነት '{permission_name}' በሲስተሙ ውስጥ የለም።",
                code="permission_not_found"
            )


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
    @staticmethod
    @transaction.atomic
    def unlock_after_pod_submission(ngo):
        """
        NEW: NGOው PoD ሰነድ ሲጭን ወዲያውኑ የሚጠራ ሎጂክ።
        ሌሎች ያልተከፈሉ (Overdue) ካምፔይኖች ከሌሉበት ብቻ ይፈታል።
        """
        deadline = timezone.now() - timedelta(days=C.COMPLIANCE['POD_DUE_DAYS'])
        
        # ሌላ የቀረ (Overdue) ካምፔይን መኖሩን ቼክ ማድረግ
        has_other_overdue = NGO.objects.filter(
            ngo_id=ngo.ngo_id,
            associated_campaigns__status='COMPLETED',
            associated_campaigns__completed_at__lte=deadline,
            associated_campaigns__pod_submitted=False
        ).exists()

        if not has_other_overdue:
            ngo.is_locked = False
            ngo.save(update_fields=['is_locked'])
            log_identity_audit(ngo.admin_user, "INSTITUTIONAL_UNLOCK", "Auto-unlocked after PoD submission.")
            return True
        return False


class GovernanceService:
    @staticmethod
    @transaction.atomic
    def update_ngo_admin(ngo, new_admin, updated_by):
        # 1. SECURITY: ስልጣን ፍተሻ
        if not updated_by.is_superuser and updated_by != ngo.admin_user:
            raise PermissionDeniedError(
                detail="ይህንን የድርጅት ርክክብ ለማከናወን ስልጣን የለዎትም።",
                code="governance_unauthorized"
            )

        # 2. VALIDATION: አዲሱ አድሚን በፋይዳ የተረጋገጠ መሆኑን ቼክ እናደርጋለን
        if new_admin.trust_level < C.TRUST_LEVELS['VERIFIED']:
            raise IdentityError(
                detail="የ NGO የበላይ ሃላፊ መሆን የሚችለው በፋይዳ የተረጋገጠ ተጠቃሚ ብቻ ነው።",
                code="new_admin_not_verified"
            )

        old_admin = ngo.admin_user

        # 3. አዲሱን አድሚን ወደ ሰራተኛነት ከፍ ማድረግ
        new_admin.is_staff = True
        new_admin.ngo = ngo
        new_admin.mfa_enabled = True 
        new_admin.save()

        # 4. በ NGO ሞዴል ላይ ለውጡን መመዝገብ
        ngo.admin_user = new_admin
        ngo.save(update_fields=['admin_user'])

        log_identity_audit(updated_by, "GOVERNANCE_CHANGE", f"Admin Transfer: From {old_admin.full_name} to {new_admin.full_name}")
        return ngo
class ReputationService:
    @staticmethod
    @transaction.atomic
    def blacklist_user_locally(reviewer, target_user, reason):
        # 1. SECURITY: ሪፖርት አድራጊው የ NGO ሰራተኛ መሆኑን ማረጋገጥ
        if not reviewer.is_staff or not reviewer.ngo:
            raise PermissionDeniedError(
                detail="ተጠቃሚን ብላክሊስት ለማድረግ የ NGO ሰራተኛ መሆን አለብዎት።",
                code="unauthorized_reporting"
            )

        # 2. በ NGO_BLACKLIST ሰንጠረዥ ማስረጃውን መመዝገብ
        NGOBlacklist.objects.get_or_create(
            ngo=reviewer.ngo,
            user=target_user,
            defaults={'reason': reason, 'reviewer': reviewer}
        )

        # 3. ልዩ የሆኑ NGOዎችን ቁጥር መቁጠር (Distinct NGOs)
        blacklist_count = NGOBlacklist.objects.filter(user=target_user).values('ngo').distinct().count()

        # 4. Global Ban Logic (ከ 3 በላይ NGOዎች ሪፖርት ካደረጉ)
        if blacklist_count >= 3:
            # --- ዋናው ለውጥ እዚህ ጋር ነው ---
            target_user.is_banned = True  # እንደ ወንጀለኛ ታግዷል
            target_user.is_active = False # ወደ ሲስተሙ እንዳይገባ ተዘግቷል
            target_user.ban_reason = f"Automated Ban: Flagged by {blacklist_count} separate NGOs."
            target_user.save(update_fields=['is_banned', 'is_active', 'ban_reason'])
            
            # 5. Fayda Blacklist መመዝገብ (ካለው)
            if target_user.fayda_status:
                # ማሳሰቢያ፡ fayda_id በ hash ተደርጎ መቀመጥ አለበት
                import hashlib
                f_id = getattr(target_user, 'fayda_id', str(target_user.user_id))
                fayda_hash = hashlib.sha256(f_id.encode()).hexdigest()

                GlobalFaydaBlacklist.objects.get_or_create(
                    fayda_id_hash=fayda_hash,
                    defaults={
                        'reason': target_user.ban_reason, 
                        'original_user': target_user
                    }
                )
            
            log_identity_audit(target_user, "GLOBAL_BAN_EXECUTED", f"User permanently banned after {blacklist_count} reports.")
            
        return blacklist_count