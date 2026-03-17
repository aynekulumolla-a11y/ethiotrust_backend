import logging
from django.db import transaction
from .schemas import *
from django.conf import settings
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, status, permissions, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django.contrib.auth import authenticate
from django.contrib.auth import update_session_auth_hash
from rest_framework_simplejwt.tokens import RefreshToken
from .utils import log_identity_audit

# Logging ዝግጅት
logger = logging.getLogger(__name__)

# ያንተ Custom Exceptions
from core.exceptions import (
    IdentityError, ServiceUnavailableError, 
    PermissionDeniedError, ComplianceError
)

# Serializers
from .serializers import (
    UserSerializer, FaydaVerificationSerializer, 
    NGOStaffSerializer, UserPermissionSerializer, 
    NGOSerializer, UserBlacklistSerializer
)

# Services
from .services import (
    IdentityVerificationService, ProfileService, 
    SocialAuthService, StaffService, PermissionService, 
    NGOService, ComplianceService, ReputationService, 
    GovernanceService
)

# Permissions & Models (ቀድሞ የጻፍካቸው)
from .models import (
    NGOStaff, UserPermission, NGO, User, 
    NGOBlacklist, GlobalFaydaBlacklist
)
from .permissions import (
    IsIdentityClean, IsMFAEnforced, IsTenantMember, 
    IsNGOAdminOnly, FaydaCircuitBreaker
)
class AuthViewSet(viewsets.GenericViewSet):
    """
    IAM Module: Comprehensive Authentication & Identity ViewSet.
    ከ IdentityVerificationService እና SocialAuthService ጋር ፍጹም የተጣጣመ።
    """
    serializer_class = UserSerializer

    def get_permissions(self):
        # 1. ያለ Token (ያለ መግቢያ) እንዲሰሩ የሚፈቀድላቸው ተግባራት
        # 'login' እና 'verify_mfa' የግድ እዚህ መካተት አለባቸው!
        allow_any_actions = [
            'register', 
            'social_auth', 
            'verify_email_otp', 
            'resend_otp',
            'forgot_password', 
            'reset_password',
            'login',      # <--- ይሄ ነው Loginን የሚያስገባው
            'verify_mfa'   # <--- ይሄ ነው MFA ማረጋገጫን የሚያስገባው
        ]
        
        if self.action in allow_any_actions:
            return [permissions.AllowAny()]
        
        # 2. ለፋይዳ ማረጋገጫ ብቻ Circuit Breaker
        if self.action == 'upgrade_to_fayda':
            return [permissions.IsAuthenticated(), FaydaCircuitBreaker()]
            
        # 3. ለሌሎች (እንደ toggle-mfa, manage_profile ላሉ) Token የግድ ነው
        return [permissions.IsAuthenticated(), IsIdentityClean()]

    # --- 1. Registration & Verification ---
    
    
    @REGISTER_SCHEMA
    @action(detail=False, methods=['post'])
    def register(self, request):
        """1. Register (Local) - መጀመሪያ አካውንት ይፈጥራል፣ ግን Token አይሰጥም"""
        serializer = self.get_serializer(data=request.data)
        
        if serializer.is_valid():
            # IdentityVerificationService.register_local_userን ይጠራል
            # ተጠቃሚው is_active=False ሆኖ ይፈጠራል፣ ኮድም ወደ ኢሜሉ ይላካል
            user = serializer.save() 
            
            # --- ለውጡ እዚህ ጋር ነው ---
            # ገና ስላልተረጋገጠ 'tokens' አንልክም
            return Response({
                "status": "pending_verification",
                "message": "እባክዎ ወደ ኢሜልዎ የተላከውን ባለ 6 አሃዝ ኮድ ያስገቡ።",
                "user": {
                    "user_id": user.user_id,
                    "email": user.email,
                    "phone_number": user.phone_number
                },
                "next_step": "/api/v1/auth/verify-email/"
            }, status=status.HTTP_201_CREATED)
            
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    @VERIFY_EMAIL_SCHEMA
    @action(detail=False, methods=['post'], url_path='verify-email')
    def verify_email_otp(self, request):
        email = request.data.get('email')
        otp = request.data.get('otp')
        
        if IdentityVerificationService.verify_and_consume_otp(email, otp):
            user = User.objects.filter(email=email).first()
            if not user:
                return Response({"status": "error", "error": "ተጠቃሚው አልተገኘም።"}, status=404)

            # --- አዲሱ የደህንነት ፍተሻ ---
            if user.is_banned:
                return Response({
                    "status": "error", 
                    "error": "ይህ አካውንት በህግ ጥሰት ምክንያት የታገደ ስለሆነ ማግበር አይቻልም።"
                }, status=status.HTTP_403_FORBIDDEN)
            # ------------------------

            user.is_active = True
            user.save(update_fields=['is_active'])

            refresh = RefreshToken.for_user(user)
            return Response({
                "status": "success",
                "message": "ኢሜልዎ ተረጋግጧል።",
                "user": UserSerializer(user).data,
                "tokens": {
                    "refresh": str(refresh),
                    "access": str(refresh.access_token)
                }
            }, status=status.HTTP_200_OK)

        return Response({"status": "error", "error": "የተሳሳተ ወይም ጊዜው ያለፈበት ኮድ።"}, status=400)
    
    @RESEND_OTP_SCHEMA
    @action(detail=False, methods=['post'], url_path='resend-otp')
    def resend_otp(self, request):
        """OTP ያልደረሳቸው ተጠቃሚዎች በኢሜል እንዲጠይቁ ያስችላል"""
        email = request.data.get('email')
        
        if not email:
            return Response({"error": "ኢሜል ማስገባት ግዴታ ነው።"}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(email=email).first()
        
        if not user:
            return Response({"error": "ተጠቃሚው አልተገኘም።"}, status=status.HTTP_404_NOT_FOUND)

        # ተጠቃሚው ቀድሞውኑ Active ከሆነ ደግሞ መላክ አያስፈልግም
        if user.is_active:
            return Response({"message": "ይህ አካውንት ቀድሞውኑ የነቃ (Active) ነው።"}, status=status.HTTP_400_BAD_REQUEST)

        # ሚድልዌር ውስጥ የሰራነውን የ Ban Check እዚህም በከፊል እንጠቀማለን
        if user.is_banned:
            return Response({"error": "ይህ አካውንት የታገደ ስለሆነ ኮድ መላክ አይቻልም።"}, status=status.HTTP_403_FORBIDDEN)

        # ሰርቪሱን መጥራት (ሼፉ ስራውን ይጀምራል)
        IdentityVerificationService.send_otp_email(user)
        
        return Response({
            "status": "success",
            "message": "አዲስ የማረጋገጫ ኮድ ወደ ኢሜልዎ ተልኳል።"
        }, status=status.HTTP_200_OK)
    @SOCIAL_AUTH_SCHEMA
    @action(detail=False, methods=['post'], url_path='social-auth')
    def social_auth(self, request):
        """
        UC-03: Social Authentication (Google/Facebook).
        Frontend-ዱ 'provider' እና 'token' (ID Token) ብቻ ይልካል።
        """
        provider = request.data.get('provider')
        token = request.data.get('token')

        # 1. መረጃው መሟላቱን ቼክ እናደርጋለን
        if not provider or not token:
            return Response(
                {"error": "Provider and Token are required."}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # 2. ሰርቪሱን እንጠራለን - ሰርቪሱ ራሱ Verify አድርጎ ተጠቃሚውን ያመጣል
            user = SocialAuthService.register_or_login_social(provider, token)
            
            # 3. ለተጠቃሚው JWT Token እናመነጫለን
            refresh = RefreshToken.for_user(user)
            
            return Response({
                "message": "Login successful",
                "user": UserSerializer(user).data,
                "tokens": {
                    "refresh": str(refresh),
                    "access": str(refresh.access_token)
                }
            }, status=status.HTTP_200_OK)

        except IdentityError as e:
            # ያንተ Custom IdentityError (ለምሳሌ አካውንቱ የታገደ ከሆነ)
            return Response({"error": e.detail, "code": e.code}, status=e.status_code)
            
        except Exception as e:
            # ሌሎች ያልተጠበቁ ስህተቶች
            logger.error(f"Unexpected Social Auth Error: {str(e)}")
            return Response({"error": "An unexpected error occurred during social authentication."}, status=500)
    
    @LOGIN_SCHEMA
    @action(detail=False, methods=['post'], permission_classes=[permissions.AllowAny])
    def login(self, request):
        email = request.data.get('email')
        password = request.data.get('password')
        
        user = authenticate(email=email, password=password)

        if not user:
            return Response({"error": "የተሳሳተ email ወይም የይለፍ ቃል"}, status=401)

        # --- አዲሱ የደህንነት ፍተሻ (FIX) ---
        if user.is_banned:
            log_identity_audit(user, "BANNED_LOGIN_ATTEMPT", "Banned user tried to login.")
            return Response({
                "error": "ይህ አካውንት በህግ ጥሰት ምክንያት የታገደ ነው።",
                "code": "account_banned"
            }, status=403)
        # -------------------------------

        if user.mfa_enabled:
            if user.mfa_type == 'EMAIL':
                IdentityVerificationService.send_otp_email(user)
            
            return Response({
                "mfa_required": True,
                "mfa_type": user.mfa_type,
                "email": user.email if user.mfa_type == 'EMAIL' else None,
                "message": "እባክዎ ባለሁለት ደረጃ ማረጋገጫ ኮድዎን ያስገቡ።"
            }, status=200)

        refresh = RefreshToken.for_user(user)
        return Response({
            "user": UserSerializer(user).data,
            "tokens": {"refresh": str(refresh), "access": str(refresh.access_token)}
        })

    @VERIFY_MFA_SCHEMA
    @action(detail=False, methods=['post'], permission_classes=[permissions.AllowAny], url_path='verify-mfa')
    def verify_mfa(self, request):
        email = request.data.get('email')
        code = request.data.get('code')
        
        user = User.objects.filter(email=email).first()
        if not user:
            return Response({"error": "ተጠቃሚው አልተገኘም"}, status=404)

        # --- እዚህም ጋር ቼክ ማድረግ አለብን (FIX) ---
        if user.is_banned:
            return Response({"error": "አካውንቱ የታገደ ስለሆነ መቀጠል አይቻልም።"}, status=403)
        # ---------------------------------------

        is_valid = ProfileService.verify_mfa_code(user, code)
        
        if is_valid:
            refresh = RefreshToken.for_user(user)
            return Response({
                "user": UserSerializer(user).data,
                "tokens": {"refresh": str(refresh), "access": str(refresh.access_token)}
            })
        
        return Response({"error": "የተሳሳተ የማረጋገጫ ኮድ"}, status=400)
        
        return Response({"error": "የተሳሳተ የማረጋገጫ ኮድ"}, status=400)
    @MANAGE_PROFILE_SCHEMA
    @action(detail=False, methods=['get', 'patch'], url_path='me')
    def manage_profile(self, request):
        """4 & 5. My Status (GET) & Update Profile (PATCH)"""
        user = request.user
        if request.method == 'PATCH':
            serializer = self.get_serializer(user, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data)
            return Response(serializer.errors, status=400)
        
        serializer = self.get_serializer(user)
        return Response(serializer.data)

    @UPGRADE_FAYDA_SCHEMA
    @action(detail=False, methods=['post'], url_path='upgrade-fayda')
    def upgrade_to_fayda(self, request):
        """6. Upgrade to Fayda - ማንነትን በፋይዳ የማረጋገጫ Endpoint"""
        serializer = FaydaVerificationSerializer(data=request.data)
        
        if serializer.is_valid():
            try:
                # ሰርቪሱን እንጠራለን
                user, msg = IdentityVerificationService.upgrade_to_level_2(
                    user=request.user, 
                    fayda_id=serializer.validated_data['fayda_id']
                )
                return Response({
                    "status": "success",
                    "trust_level": user.trust_level, 
                    "message": "ማንነትዎ በፋይዳ በተሳካ ሁኔታ ተረጋግጧል!"
                }, status=status.HTTP_200_OK)

            except (IdentityError, ServiceUnavailableError) as e:
                # በሰርቪሱ የተወረወሩ የታወቁ ስህተቶችን መያዝ
                return Response({
                    "status": "error",
                    "error": str(e.detail),
                    "code": e.code
                }, status=status.HTTP_400_BAD_REQUEST)
                
            except Exception as e:
                # ያልታሰቡ ስህተቶች ካሉ
                return Response({
                    "status": "error",
                    "error": "የማይታወቅ ስህተት ገጥሟል። እባክዎ ቆይተው ይሞክሩ።"
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # --- 3. Password Recovery ---
    @FORGOT_PASSWORD_SCHEMA
    @action(detail=False, methods=['post'], url_path='forgot-password')
    def forgot_password(self, request):
        """7. Forgot Password - IdentityVerificationService.send_otp_emailን ይጠራል"""
        email = request.data.get('email')
        user = User.objects.filter(email=email).first()
        if user:
            IdentityVerificationService.send_otp_email(user)
            return Response({"message": "የማረጋገጫ ኮድ ወደ ኢሜልዎ ተልኳል።"})
        return Response({"error": "ኢሜሉ አልተገኘም"}, status=404)

    @RESET_PASSWORD_SCHEMA
    @action(detail=False, methods=['post'], url_path='reset-password')
    def reset_password(self, request):
        """8. Reset Password - (ኮዱን አረጋግጦ ወዲያውኑ ያጠፋል)"""
        email = request.data.get('email')
        otp = request.data.get('otp')
        new_password = request.data.get('new_password')
        
        if not email or not otp or not new_password:
            return Response({"error": "ኢሜል፣ ኮድ እና አዲስ የይለፍ ቃል ያስፈልጋሉ።"}, status=400)

        # 1. ማዕከላዊውን verify_and_consume_otp እንጥራለን (በዚያውም ካች ይጠፋል)
        if IdentityVerificationService.verify_and_consume_otp(email, otp):
            user = User.objects.filter(email=email).first()
            if not user:
                return Response({"error": "ተጠቃሚው አልተገኘም።"}, status=404)
            
            # 2. አዲሱን ፓስወርድ እናስቀምጣለን
            user.set_password(new_password)
            user.save()
            
            log_identity_audit(user, "PASSWORD_RESET", "Password changed via OTP.")
            
            return Response({
                "status": "success",
                "message": "የይለፍ ቃልዎ በተሳካ ሁኔታ ተቀይሯል። አሁን መግባት ይችላሉ።"
            }, status=200)

        return Response({
            "status": "error", 
            "error": "የተሳሳተ ወይም ጊዜው ያለፈበት ኮድ።"
        }, status=400)

    # --- 4. Security & Sessions ---
    @CHANGE_PASSWORD_SCHEMA
    @action(detail=False, methods=['post'], url_path='change-password')
    def change_password(self, request):
        """9. Change Password (Authenticated User)"""
        user = request.user
        if not user.check_password(request.data.get("old_password")):
            return Response({"error": "የድሮው የይለፍ ቃል የተሳሳተ ነው።"}, status=400)
        user.set_password(request.data.get("new_password"))
        user.save()
        update_session_auth_hash(request, user)
        return Response({"message": "የይለፍ ቃልዎ ተቀይሯል።"})

    
    @TOGGLE_MFA_SCHEMA
    @action(detail=False, methods=['post'], url_path='toggle-mfa')
    def toggle_mfa(self, request):
        enable = request.data.get('enable', True)
        mfa_type = request.data.get('mfa_type', 'EMAIL')
        verification_code = request.data.get('verification_code') or request.data.get('old_code')
        
        try:
            user = ProfileService.toggle_mfa(
                request.user, 
                enable=enable, 
                mfa_type=mfa_type, 
                verification_code=verification_code
            )
            
            # --- የስኬት ምላሽ (Success Responses) ---
            if enable:
                # ሁኔታ 1: ወደ TOTP መቀየር (ገና ማረጋገጫ ያስፈልገዋል)
                if mfa_type == 'TOTP':
                    return Response({
                        "status": "pending",
                        "message": "የTOTP MFA ዝግጅት ተጀምሯል። እባክዎ አዲሱን የApp ኮድ በ /confirm-mfa-setup/ ያረጋግጡ።",
                        "mfa_type": "TOTP",
                        "otp_uri": ProfileService.get_totp_uri(user),
                        "mfa_secret": user.mfa_secret
                    }, status=status.HTTP_200_OK)
                
                # ሁኔታ 2: ወደ EMAIL መቀየር (እዚሁ ተጠናቋል)
                return Response({
                    "status": "success",
                    "message": "MFA በተሳካ ሁኔታ ወደ EMAIL ተቀይሯል።",
                    "mfa_type": "EMAIL",
                    "mfa_enabled": True
                }, status=status.HTTP_200_OK)
            
            # ሁኔታ 3: MFAን ሙሉ በሙሉ ማጥፋት
            return Response({
                "status": "success", 
                "message": "MFA በተሳካ ሁኔታ ጠፍቷል።"
            }, status=status.HTTP_200_OK)

        except IdentityError as e:
            # ኮድ ገና ሲጠየቅ (Challenge)
            if e.code == "verification_required":
                return Response({
                    "status": "verification_required",
                    "message": str(e.detail),
                    "code": e.code,
                    "next_step": "/api/v1/auth/confirm-mfa-setup/"
                }, status=status.HTTP_202_ACCEPTED)
            
            # ሌሎች ስህተቶች
            return Response({
                "status": "error",
                "error": str(e.detail),
                "code": e.code
            }, status=status.HTTP_400_BAD_REQUEST)
            
        except Exception as e:
            return Response(
                {"status": "error", "error": "የማይታወቅ ስህተት ገጥሟል።"}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    @CONFIRM_MFA_SETUP_SCHEMA
    @action(detail=False, methods=['post'], url_path='confirm-mfa-setup')
    def confirm_mfa_setup(self, request):
        """
        ደረጃ 2፡ ኮዱን አረጋግጦ MFAን በይፋ ማብሪያ (Confirm)
        ተጠቃሚው ኮዱን ሲልክ ብቻ 'mfa_enabled' ወደ True ይቀየራል።
        """
        code = request.data.get('code')
        if not code:
            return Response({
                "status": "error",
                "error": "የማረጋገጫ ኮድ ያስፈልጋል።"
            }, status=status.HTTP_400_BAD_REQUEST)
            
        # ሰርቪሱ ኮዱን አረጋግጦ በይፋ ያበራዋል
        success, message = ProfileService.confirm_and_enable_mfa(request.user, code)
        
        if success:
            return Response({
                "status": "success", 
                "message": message,
                "mfa_enabled": True,  # <--- ይህ ለ Frontend በጣም ጠቃሚ ነው
                "mfa_type": request.user.mfa_type # የትኛው እንደበራ ለማወቅ
            }, status=status.HTTP_200_OK)
        
        return Response({
            "status": "error",
            "error": message,
            "code": "invalid_verification_code"
        }, status=status.HTTP_400_BAD_REQUEST)
    @LOGOUT_SCHEMA
    @action(detail=False, methods=['post'])
    @action(detail=False, methods=['post'])
    def logout(self, request):
        """11. Logout - Blacklist Refresh Token"""
        try:
            token = RefreshToken(request.data.get("refresh"))
            token.blacklist()
            return Response({"message": "በሰላም ወጥተዋል።"}, status=205)
        except: return Response({"error": "Invalid Token"}, status=400)
@extend_schema_view(**ADMIN_NGO_VIEWSET_SCHEMAS)
class AdminIAMViewSet(viewsets.ModelViewSet):
    """
    SYSTEM ADMIN MODULE (SRS 3.4.2.2):
    ለ EthioTrust ሲስተም አስተዳዳሪዎች ብቻ (Super-admins) የተሰጠ ስልጣን።
    አዳዲስ NGOዎችን መመዝገብ፣ መቆለፍ እና የሲስተም ጤንነትን መከታተያ።
    """
    queryset = NGO.objects.all().select_related('admin_user', 'onboarded_by')
    serializer_class = NGOSerializer
    
    # የደህንነት ጥበቃ (Superuser ብቻ + MFA የግድ ነው)
    # ማሳሰቢያ፡ IsAdminUser የ django is_superuser ፍላግን ቼክ ያደርጋል
    permission_classes = [permissions.IsAdminUser, IsMFAEnforced]

    # ==========================================
    # 1. NGO Onboarding (ተቋማዊ ምዝገባ)
    # ==========================================
    def perform_create(self, serializer):
        """
        NGOService.onboard_ngo በመጥራት NGOውን ይፈጥራል፣ 
        የተመደበውን አድሚን ወደ 'Staff' ከፍ ያደርጋል፣ MFA ያስገድዳል።
        """
        # Serializer.save() በውስጡ NGOService.onboard_ngoን ይጠራል
        serializer.save()

    # ==========================================
    # 2. Automated Compliance (የፖሊሲ ማስከበር)
    # ==========================================
    

    @FORCE_COMPLIANCE_SCHEMA
    @action(detail=False, methods=['post'], url_path='run-compliance-check')
    def force_compliance_check(self, request):
        """
        UC-06: Midnight Policeman Logic.
        ሪፖርት (PoD) ያላቀረቡ NGOዎችን በሲስተም ደረጃ ፈልጎ ማገጃ።
        ይህ ተግባር በየቀኑ በክሮን ጆብ (Cron Job) ቢጠራም፣ አድሚኑ እዚህ ጋር በእጅ ማስነሳት ይችላል።
        """
        lock_count = ComplianceService.run_daily_lock_check()
        
        return Response({
            "status": "success",
            "execution_time": request.now if hasattr(request, 'now') else None,
            "locked_ngos_count": lock_count,
            "message": f"የፓሊሲ ፍተሻ ተጠናቋል። {lock_count} ድርጅቶች በህግ ጥሰት ታግደዋል።"
        }, status=status.HTTP_200_OK)

    # ==========================================
    # 3. Governance & Control (ቁጥጥር)
    # ==========================================
    @TOGGLE_NGO_LOCK_SCHEMA
    @action(detail=True, methods=['post'], url_path='toggle-lock')
    def toggle_ngo_lock(self, request, pk=None):
        """
        NGOዎችን በእጅ ለመቆለፍ ወይም ለመፍታት (Manual Override)።
        ለምሳሌ፦ አንድ NGO የታገደበትን ሰነድ ሲያሟላ መፍቻ ያገለግላል።
        """
        ngo = self.get_object()
        current_status = ngo.is_locked
        
        ngo.is_locked = not current_status
        ngo.save(update_fields=['is_locked'])
        
        # ኦዲት ሎግ (Audit Log)
       
        log_identity_audit(
            request.user, 
            "MANUAL_LOCK_TOGGLE", 
            f"NGO '{ngo.ngo_name}' status changed to {'Locked' if ngo.is_locked else 'Unlocked'}"
        )
        
        return Response({
            "ngo_name": ngo.ngo_name,
            "is_locked": ngo.is_locked,
            "status": "Updated Successfully"
        }, status=status.HTTP_200_OK)

    @NGO_AUDIT_TRAIL_SCHEMA
    @action(detail=True, methods=['get'], url_path='audit-trail')
    def get_ngo_audit_trail(self, request, pk=None):
        """የአንድን NGO ታሪክ (ምዝገባ፣ እገዳ፣ የሰራተኛ ለውጥ) ማያ Endpoint።"""
        ngo = self.get_object()
        # እዚህ ጋር ከ AuditLog ሞዴል ዳታውን ማምጣት ይቻላል (ወደፊት የሚሰራ)
        return Response({"message": f"Audit trail for {ngo.ngo_name} is under development."})
@extend_schema_view(**NGO_STAFF_VIEWSET_SCHEMAS)
class NGOStaffViewSet(viewsets.ModelViewSet):
    """
    IAM Module: NGO Workforce & Governance (SRS 3.4.2.3).
    በ NGO አድሚን ብቻ የሚከናወኑ ተግባራት (Staffing, PBAC, and Official Pardons)።
    """
    queryset = NGOStaff.objects.all()
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['staff_role', 'is_active', 'can_approve']
    search_fields = ['user__full_name', 'user__phone_number']

    def get_serializer_class(self):
        if self.action in ['grant_access', 'list_permissions']:
            return UserPermissionSerializer
        if self.action == 'manage_ngo':
            return NGOSerializer
        if self.action in ['blacklist_user', 'pardon_user']:
            return UserBlacklistSerializer
        return NGOStaffSerializer

    def get_permissions(self):
        """
        አድሚን-ተኮር ፐርሚሽኖች፡
        - ዝርዝር ማየት (List/Retrieve) ለማንኛውም ሰራተኛ ይፈቀዳል።
        - ወሳኝ ለውጦች (ቅጥር፣ ስልጣን መስጠት፣ ይቅርታ) ግን ለአድሚን ብቻ።
        """
        base_guards = [permissions.IsAuthenticated(), IsIdentityClean(), IsMFAEnforced(), IsTenantMember()]
        
        # የአድሚን ብቻ ተግባራት (Critical Admin Actions)
        admin_actions = [
            'create', 'update', 'partial_update', 'destroy', 
            'grant_access', 'blacklist_user', 'pardon_user'
        ]
        
        if self.action in admin_actions:
            return [*base_guards, IsNGOAdminOnly()]
            
        return base_guards

    def get_queryset(self):
        """Multi-tenant Isolation: የራሱን ድርጅት ሰራተኞች ብቻ።"""
        user = self.request.user
        if user.is_superuser:
            return NGOStaff.objects.all().select_related('user', 'ngo')
        return NGOStaff.objects.filter(ngo=user.ngo).select_related('user', 'ngo')

    # --- 1. Staff Management ---
    def perform_destroy(self, instance):
        """ሰራተኛን አውርዶ ወደ Normal User መመለስ።"""
        StaffService.demote_to_normal_user(
            admin_user=self.request.user, 
            staff_instance=instance
        )
        instance.delete()

    # --- 2. PBAC (Access Control) ---
    @GRANT_ACCESS_SCHEMA
    @action(detail=True, methods=['post'], url_path='grant-access')
    def grant_access(self, request, pk=None):
        staff_member = self.get_object()
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            serializer.save(user=staff_member.user, granted_by=request.user)
            return Response({"message": f"ለ {staff_member.user.full_name} ስልጣን ተሰጥቷል።"})
        return Response(serializer.errors, status=400)

    # --- 3. Reputation & Pardon (The Admin Power) ---
    @BLACKLIST_USER_SCHEMA
    @action(detail=False, methods=['post'], url_path='blacklist-user')
    def blacklist_user(self, request):
        """አድሚኑ በይፋ አንድን ተጠቃሚ ድርጅቱ እንዳያስተናግደው ማገጃ።"""
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            target_user = User.objects.get(phone_number=serializer.validated_data['phone_number'])
            ReputationService.blacklist_user_locally(
                reviewer=request.user,
                target_user=target_user,
                reason=serializer.validated_data['reason']
            )
            return Response({"message": "ተጠቃሚው በድርጅቱ ስም ታግዷል።"})
        return Response(serializer.errors, status=400)

    @PARDON_USER_SCHEMA
    @action(detail=False, methods=['post'], url_path='pardon-user')
    def pardon_user(self, request):
        """
        ይቅርታ ማድረግ (Admin Only)። 
        አንድ ተጠቃሚ ከጥቁር መዝገብ እንዲወጣ የሚፈቀደው በአድሚኑ ውሳኔ ብቻ ነው።
        """
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            phone = serializer.validated_data['phone_number']
            deleted, _ = NGOBlacklist.objects.filter(
                ngo=request.user.ngo, 
                user__phone_number=phone
            ).delete()
            
            if deleted:
                return Response({"message": "ተጠቃሚው ከጥቁር መዝገብ ወጥቷል። (Pardoned)"})
            return Response({"error": "ተጠቃሚው በጥቁር መዝገብ ውስጥ የለም።"}, status=404)
        return Response(serializer.errors, status=400)

    # --- 4. NGO Info ---
    @MANAGE_NGO_SCHEMA
    @action(detail=False, methods=['get', 'patch'], url_path='my-ngo')
    def manage_ngo(self, request):
        ngo = request.user.ngo
        if request.method == 'PATCH':
            serializer = self.get_serializer(ngo, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data)
            return Response(serializer.errors, status=400)
        return Response(self.get_serializer(ngo).data)

@extend_schema_view(**REPUTATION_VIEWSET_SCHEMAS)
class ReputationViewSet(viewsets.GenericViewSet):
    """
    IAM Module: Reputation & Trust Management (SRS 3.4.1).
    የፊት መስመር ሰራተኞች (Reviewers) አጭበርባሪዎችን ሪፖርት የሚያደርጉበት ማዕከል።
    ይህ ክፍል EthioTrust ከአጭበርባሪዎች የጸዳ እንዲሆን ይረዳል።
    """
    
    # ማንኛውም የድርጅቱ ሰራተኛ (MFA የበራለት) ሪፖርት ማድረግ ይችላል።
    permission_classes = [permissions.IsAuthenticated, IsMFAEnforced, IsIdentityClean, IsTenantMember]

    # ==========================================
    # 1. Reporting Logic (አጭበርባሪን ሪፖርት ማድረጊያ)
    # ==========================================
    @action(detail=False, methods=['post'], url_path='report-user')
    def report_and_blacklist(self, request):
        """
        UC-03: Fraud Prevention.
        የ NGO ሰራተኛ (Reviewer) የሀሰት ካምፔይን የከፈተን ተጠቃሚ ሪፖርት ማድረጊያ።
        3 ድርጅቶች ሪፖርት ካደረጉት በሲስተም ደረጃ (Global Ban) ይታገዳል።
        """
        serializer = UserBlacklistSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        reviewer = request.user
        target_phone = serializer.validated_data['phone_number']
        reason = serializer.validated_data.get('reason', "ተደጋጋሚ የሀሰት ካምፔይን ሙከራ")

        try:
            target_user = User.objects.get(phone_number=target_phone)
            
            # ReputationService: Local Blacklist ይፈጥራል፣ የሪፖርት ብዛት ይቆጥራል፣ 
            # አስፈላጊ ከሆነም Global Ban ይጥላል።
            blacklist_count = ReputationService.blacklist_user_locally(
                reviewer=reviewer,
                target_user=target_user,
                reason=reason
            )

            is_globally_banned = not target_user.is_active
            message = f"ተጠቃሚው '{target_user.full_name}' በጥቁር መዝገብ ውስጥ ገብቷል።"
            
            if is_globally_banned:
                message += f" በ {blacklist_count} ድርጅቶች ሪፖርት ስለተደረገ በሲስተም ደረጃ ታግዷል።"

            return Response({
                "status": "success",
                "message": message,
                "current_report_count": blacklist_count,
                "is_globally_banned": is_globally_banned
            }, status=status.HTTP_201_CREATED)

        except User.DoesNotExist:
            return Response({"error": "ተጠቃሚው አልተገኘም"}, status=status.HTTP_404_NOT_FOUND)

    # ==========================================
    # 2. Blacklist Management (የዝርዝር ማያ)
    # ==========================================
    @action(detail=False, methods=['get'], url_path='my-blacklist')
    def list_ngo_blacklist(self, request):
        """
        ሰራተኞች ድርጅታቸው ያገዳቸውን ሰዎች ዝርዝር እንዲያዩ ይፈቅዳል።
        (Data Isolation: የራሳቸውን NGO ዝርዝር ብቻ ነው ማየት የሚችሉት)
        """
        blacklist = NGOBlacklist.objects.filter(
            ngo=request.user.ngo
        ).select_related('user', 'reviewer')
        
        data = [{
            "user_name": item.user.full_name,
            "phone": item.user.phone_number,
            "reason": item.reason,
            "reported_by": item.reviewer.full_name,
            "created_at": item.created_at
        } for item in blacklist]

        return Response(data, status=status.HTTP_200_OK)
