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
from drf_spectacular.utils import extend_schema_view

# Logger Configuration
logger = logging.getLogger(__name__)

# Core Custom Exceptions
from core.exceptions import (
    IdentityError, ServiceUnavailableError
)

# Identity Serializers
from .serializers import (
    UserSerializer, FaydaVerificationSerializer, 
    NGOStaffSerializer, UserPermissionSerializer, 
    NGOSerializer, UserBlacklistSerializer, 
    VerifyEmailSerializer, ResendOTPSerializer,
    SocialAuthSerializer, LoginSerializer,
    VerifyMFASerializer, ForgotPasswordSerializer,
    ResetPasswordSerializer, ChangePasswordSerializer,
    ToggleMFASerializer, ConfirmMFASetupSerializer
)

# Identity Services
from .services import (
    IdentityVerificationService, ProfileService, 
    SocialAuthService, StaffService, 
     ComplianceService, ReputationService
)
   

# Models and Permissions
from .models import (
    NGOStaff, NGO, User, 
    NGOBlacklist
)
from .permissions import (
    IsIdentityClean, IsMFAEnforced, IsTenantMember, 
    IsNGOAdminOnly, FaydaCircuitBreaker
)

class AuthViewSet(viewsets.GenericViewSet):
    """
    IAM Module: Comprehensive Authentication & Identity ViewSet.
    Standardized for OpenAPI 3.0 (Swagger) compatibility.
    """
    # Base serializer for general schema discovery
    serializer_class = UserSerializer 

    def get_serializer_class(self):
        """
        Dynamically returns the appropriate serializer based on the action.
        This is critical for Swagger UI to render the correct input forms.
        """
        if self.action == 'upgrade_to_fayda':
            return FaydaVerificationSerializer
        if self.action in ['register', 'manage_profile']:
            return UserSerializer
        if self.action == 'verify_email_otp':
            return VerifyEmailSerializer 
        if self.action == 'resend_otp':
            return ResendOTPSerializer 
        if self.action == 'social_auth':
            return SocialAuthSerializer
        if self.action == 'login':
            return LoginSerializer
        if self.action == 'verify_mfa':
            return VerifyMFASerializer
        if self.action == 'forgot_password':
            return ForgotPasswordSerializer
        if self.action == 'reset_password':
            return ResetPasswordSerializer
        if self.action == 'change_password':
            return ChangePasswordSerializer
        if self.action == 'toggle_mfa':
            return ToggleMFASerializer
        if self.action == 'confirm_mfa_setup':
            return ConfirmMFASetupSerializer
        if self.action == 'logout':
            return LogoutSerializer
        # Add other mappings as needed (e.g., login, verify_email)
        return super().get_serializer_class()

    def get_permissions(self):
        """
        Handles public access for auth and enforced checks for profile management.
        """
        allow_any_actions = [
            'register', 'social_auth', 'verify_email_otp', 'resend_otp',
            'forgot_password', 'reset_password', 'login', 'verify_mfa'   
        ]
        
        if self.action in allow_any_actions:
            return [permissions.AllowAny()]
        
        if self.action == 'upgrade_to_fayda':
            return [permissions.IsAuthenticated(), FaydaCircuitBreaker()]
            
        return [permissions.IsAuthenticated(), IsIdentityClean()]

    # --- 1. Registration & Verification ---
    
    @REGISTER_SCHEMA
    @action(detail=False, methods=['post'])
    def register(self, request):
        """
        Creates a pending user account and triggers OTP dispatch via IdentityVerificationService.
        """
        serializer = self.get_serializer(data=request.data)
        
        if serializer.is_valid():
            # Logic: Creates user with is_active=False
            user = serializer.save() 
            
            return Response({
                "status": "pending_verification",
                "message": "Please enter the 6-digit code sent to your email.",
                "user": {
                    "user_id": user.user_id,
                    "email": user.email,
                    "phone_number": user.phone_number
                },
                # Corrected full path for API clarity
                "next_step": "/api/v1/identity/auth/verify-email/"
            }, status=status.HTTP_201_CREATED)
            
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    @VERIFY_EMAIL_SCHEMA
    @action(detail=False, methods=['post'], url_path='verify-email')
    def verify_email_otp(self, request):
        """
        Validates the email OTP and activates the user account.
        Issues JWT tokens upon successful verification.
        """
        email = request.data.get('email')
        otp = request.data.get('otp')
        
        if IdentityVerificationService.verify_and_consume_otp(email, otp):
            user = User.objects.filter(email=email).first()
            if not user:
                return Response({"status": "error", "error": "User not found."}, status=404)

            # --- Security Check ---
            # Prevent account activation if the identity is banned
            if user.is_banned:
                return Response({
                    "status": "error", 
                    "error": "This account is banned due to policy violations and cannot be activated."
                }, status=status.HTTP_403_FORBIDDEN)

            user.is_active = True
            user.save(update_fields=['is_active'])

            refresh = RefreshToken.for_user(user)
            return Response({
                "status": "success",
                "message": "Email verified successfully.",
                "user": UserSerializer(user).data,
                "tokens": {
                    "refresh": str(refresh),
                    "access": str(refresh.access_token)
                }
            }, status=status.HTTP_200_OK)

        return Response({"status": "error", "error": "Invalid or expired code."}, status=400)
    
    @RESEND_OTP_SCHEMA
    @action(detail=False, methods=['post'], url_path='resend-otp')
    def resend_otp(self, request):
        """
        Allows users to request a new OTP if the previous one was not received.
        """
        email = request.data.get('email')
        
        if not email:
            return Response({"error": "Email field is required."}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(email=email).first()
        
        if not user:
            return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)

        # Skip resending if the account is already active
        if user.is_active:
            return Response({"message": "This account is already active."}, status=status.HTTP_400_BAD_REQUEST)

        # Enforce ban check before sending communication
        if user.is_banned:
            return Response({"error": "Cannot send OTP to a banned account."}, status=status.HTTP_403_FORBIDDEN)

        # Triggering the verification service to send email
        IdentityVerificationService.send_otp_email(user)
        
        return Response({
            "status": "success",
            "message": "A new verification code has been sent to your email."
        }, status=status.HTTP_200_OK)
        
    @SOCIAL_AUTH_SCHEMA
    @action(detail=False, methods=['post'], url_path='social-auth')
    def social_auth(self, request):
        """
        UC-03: Social Authentication (Google/Facebook).
        Frontend sends 'provider' and 'token' (ID Token) for verification.
        """
        provider = request.data.get('provider')
        token = request.data.get('token')

        # 1. Validate required fields
        if not provider or not token:
            return Response(
                {"error": "Provider and Token are required."}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # 2. Invoke SocialAuthService - Handles verification and user retrieval/creation
            user = SocialAuthService.register_or_login_social(provider, token)
            
            # 3. Generate JWT tokens for the authenticated user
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
            # Handle custom IdentityError (e.g., if the account is banned)
            return Response({"error": e.detail, "code": e.code}, status=e.status_code)
            
        except Exception as e:
            # Catch unexpected system-level errors
            logger.error(f"Unexpected Social Auth Error: {str(e)}")
            return Response(
                {"error": "An unexpected error occurred during social authentication."}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
            
    @LOGIN_SCHEMA
    @action(detail=False, methods=['post'], permission_classes=[permissions.AllowAny])
    def login(self, request):
        """
        UC-01: Standard Email/Password Login.
        Supports Multi-Factor Authentication (MFA) redirection and Ban Enforcement.
        """
        email = request.data.get('email')
        password = request.data.get('password')
        
        user = authenticate(email=email, password=password)

        if not user:
            return Response({"error": "Invalid email or password."}, status=status.HTTP_401_UNAUTHORIZED)

        # --- Security Check: Ban Enforcement ---
        if user.is_banned:
            log_identity_audit(user, "BANNED_LOGIN_ATTEMPT", "Banned user tried to login.")
            return Response({
                "error": "This account has been banned due to policy violations.",
                "code": "account_banned"
            }, status=status.HTTP_403_FORBIDDEN)

        # --- MFA Check: Check if Two-Factor Authentication is enabled ---
        if user.mfa_enabled:
            if user.mfa_type == 'EMAIL':
                IdentityVerificationService.send_otp_email(user)
            
            return Response({
                "mfa_required": True,
                "mfa_type": user.mfa_type,
                "email": user.email if user.mfa_type == 'EMAIL' else None,
                "message": "Please enter your two-factor authentication code."
            }, status=status.HTTP_200_OK)

        # Generate JWT tokens for direct login if MFA is disabled
        refresh = RefreshToken.for_user(user)
        return Response({
            "user": UserSerializer(user).data,
            "tokens": {
                "refresh": str(refresh), 
                "access": str(refresh.access_token)
            }
        }, status=status.HTTP_200_OK)

    @VERIFY_MFA_SCHEMA
    @action(detail=False, methods=['post'], permission_classes=[permissions.AllowAny], url_path='verify-mfa')
    def verify_mfa(self, request):
        """
        UC-02: MFA Verification.
        Validates the second factor (OTP or TOTP) before issuing full access tokens.
        """
        email = request.data.get('email')
        code = request.data.get('code')
        
        user = User.objects.filter(email=email).first()
        if not user:
            return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)

        # --- Post-Login Security Check: Ensure user hasn't been banned during the session ---
        if user.is_banned:
            return Response({
                "error": "Account is restricted. Access denied.",
                "code": "account_banned"
            }, status=status.HTTP_403_FORBIDDEN)

        # Validate the MFA code via ProfileService
        is_valid = ProfileService.verify_mfa_code(user, code)
        
        if is_valid:
            refresh = RefreshToken.for_user(user)
            return Response({
                "user": UserSerializer(user).data,
                "tokens": {
                    "refresh": str(refresh), 
                    "access": str(refresh.access_token)
                }
            }, status=status.HTTP_200_OK)
        
        return Response({"error": "Invalid verification code."}, status=status.HTTP_400_BAD_REQUEST)
       
    @MANAGE_PROFILE_SCHEMA
    @action(detail=False, methods=['get', 'patch'], url_path='me')
    def manage_profile(self, request):
        """
        UC-04 & UC-05: My Status (GET) & Update Profile (PATCH).
        Allows authenticated users to retrieve their profile or update details partially.
        """
        user = request.user
        if request.method == 'PATCH':
            # Partial update to allow modifying specific fields without sending the full object
            serializer = self.get_serializer(user, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=status.HTTP_200_OK)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        # Default GET behavior: Return current user profile data
        serializer = self.get_serializer(user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @UPGRADE_FAYDA_SCHEMA
    @action(detail=False, methods=['post'], url_path='upgrade-fayda')
    def upgrade_to_fayda(self, request):
        """
        UC-06: Upgrade to Fayda - National Identity Verification Endpoint.
        Elevates user trust level to Level 2 upon successful validation with Fayda API.
        """
        serializer = FaydaVerificationSerializer(data=request.data)
        
        if serializer.is_valid():
            try:
                # Invoke the verification service to handle external API communication and DB updates
                user, msg = IdentityVerificationService.upgrade_to_level_2(
                    user=request.user, 
                    fayda_id=serializer.validated_data['fayda_id']
                )
                return Response({
                    "status": "success",
                    "trust_level": user.trust_level, 
                    "message": "Identity successfully verified via Fayda National ID!"
                }, status=status.HTTP_200_OK)

            except (IdentityError, ServiceUnavailableError) as e:
                # Catching known business logic or service connectivity errors
                return Response({
                    "status": "error",
                    "error": str(e.detail),
                    "code": e.code
                }, status=status.HTTP_400_BAD_REQUEST)
                
            except Exception as e:
                # Catch-all for unexpected internal system failures
                logger.error(f"Fayda Upgrade Error: {str(e)}")
                return Response({
                    "status": "error",
                    "error": "An unexpected error occurred. Please try again later."
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # --- 3. Password Recovery ---

    @FORGOT_PASSWORD_SCHEMA
    @action(detail=False, methods=['post'], url_path='forgot-password')
    def forgot_password(self, request):
        """
        UC-07: Forgot Password.
        Initiates password recovery by sending an OTP via IdentityVerificationService.
        """
        email = request.data.get('email')
        user = User.objects.filter(email=email).first()
        if user:
            IdentityVerificationService.send_otp_email(user)
            return Response({"message": "A verification code has been sent to your email."}, status=status.HTTP_200_OK)
        return Response({"error": "Email address not found."}, status=status.HTTP_404_NOT_FOUND)

    @RESET_PASSWORD_SCHEMA
    @action(detail=False, methods=['post'], url_path='reset-password')
    def reset_password(self, request):
        """
        UC-08: Reset Password.
        Validates the OTP and updates the user's password. The OTP is consumed upon successful validation.
        """
        email = request.data.get('email')
        otp = request.data.get('otp')
        new_password = request.data.get('new_password')
        
        if not email or not otp or not new_password:
            return Response({"error": "Email, OTP code, and new password are required."}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Verify and consume the OTP via IdentityVerificationService
        if IdentityVerificationService.verify_and_consume_otp(email, otp):
            user = User.objects.filter(email=email).first()
            if not user:
                return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)
            
            # 2. Securely set the new password
            user.set_password(new_password)
            user.save()
            
            log_identity_audit(user, "PASSWORD_RESET", "Password changed via OTP recovery flow.")
            
            return Response({
                "status": "success",
                "message": "Password reset successful. You can now log in with your new password."
            }, status=status.HTTP_200_OK)

        return Response({
            "status": "error", 
            "error": "Invalid or expired verification code."
        }, status=status.HTTP_400_BAD_REQUEST)

    # --- 4. Security & Sessions ---

    @CHANGE_PASSWORD_SCHEMA
    @action(detail=False, methods=['post'], url_path='change-password')
    def change_password(self, request):
        """
        UC-09: Change Password (Authenticated User).
        Allows a logged-in user to update their password after verifying the old one.
        """
        user = request.user
        old_password = request.data.get("old_password")
        new_password = request.data.get("new_password")

        if not user.check_password(old_password):
            return Response({"error": "The old password provided is incorrect."}, status=status.HTTP_400_BAD_REQUEST)
        
        user.set_password(new_password)
        user.save()
        
        # Updating the session hash to prevent the user from being logged out
        update_session_auth_hash(request, user)
        
        return Response({"message": "Your password has been updated successfully."}, status=status.HTTP_200_OK)
    
    @TOGGLE_MFA_SCHEMA
    @action(detail=False, methods=['post'], url_path='toggle-mfa')
    def toggle_mfa(self, request):
        """
        UC-10: Toggle MFA Settings.
        Allows users to enable/disable MFA or switch between EMAIL and TOTP types.
        Handles initial challenges and setup requirements for TOTP.
        """
        enable = request.data.get('enable', True)
        mfa_type = request.data.get('mfa_type', 'EMAIL')
        verification_code = request.data.get('verification_code') or request.data.get('old_code')
        
        try:
            # Delegate MFA logic to ProfileService
            user = ProfileService.toggle_mfa(
                request.user, 
                enable=enable, 
                mfa_type=mfa_type, 
                verification_code=verification_code
            )
            
            # --- Success Scenarios ---
            if enable:
                # Scenario 1: Switching to TOTP (Initial Setup initiated)
                if mfa_type == 'TOTP':
                    return Response({
                        "status": "pending",
                        "message": "TOTP MFA setup initiated. Please verify the App code via /confirm-mfa-setup/.",
                        "mfa_type": "TOTP",
                        "otp_uri": ProfileService.get_totp_uri(user),
                        "mfa_secret": user.mfa_secret
                    }, status=status.HTTP_200_OK)
                
                # Scenario 2: Switching to EMAIL (Verification completed successfully)
                return Response({
                    "status": "success",
                    "message": "MFA has been successfully set to EMAIL.",
                    "mfa_type": "EMAIL",
                    "mfa_enabled": True
                }, status=status.HTTP_200_OK)
            
            # Scenario 3: Disabling MFA entirely
            return Response({
                "status": "success", 
                "message": "MFA has been successfully disabled."
            }, status=status.HTTP_200_OK)

        except IdentityError as e:
            # Handling challenges where a verification code is required to proceed
            if e.code == "verification_required":
                return Response({
                    "status": "verification_required",
                    "message": str(e.detail),
                    "code": e.code,
                    "next_step": "/api/v1/auth/confirm-mfa-setup/"
                }, status=status.HTTP_202_ACCEPTED)
            
            # Handle other business logic errors
            return Response({
                "status": "error",
                "error": str(e.detail),
                "code": e.code
            }, status=status.HTTP_400_BAD_REQUEST)
            
        except Exception as e:
            # Catch-all for unexpected internal failures
            logger.error(f"Unexpected MFA Toggle Error: {str(e)}")
            return Response(
                {"status": "error", "error": "An unexpected error occurred during MFA setup."}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
            
    @CONFIRM_MFA_SETUP_SCHEMA
    @action(detail=False, methods=['post'], url_path='confirm-mfa-setup')
    def confirm_mfa_setup(self, request):
        """
        Step 2: MFA Confirmation.
        Validates the setup code and officially activates 'mfa_enabled' for the user.
        This ensures MFA is only enabled after a successful verification of the setup.
        """
        code = request.data.get('code')
        if not code:
            return Response({
                "status": "error",
                "error": "Verification code is required."
            }, status=status.HTTP_400_BAD_REQUEST)
            
        # Invoke ProfileService to validate the setup code and enable MFA
        success, message = ProfileService.confirm_and_enable_mfa(request.user, code)
        
        if success:
            return Response({
                "status": "success", 
                "message": message,
                "mfa_enabled": True,
                "mfa_type": request.user.mfa_type 
            }, status=status.HTTP_200_OK)
        
        return Response({
            "status": "error",
            "error": message,
            "code": "invalid_verification_code"
        }, status=status.HTTP_400_BAD_REQUEST)
        
    @LOGOUT_SCHEMA
    @action(detail=False, methods=['post'])
    def logout(self, request):
        """
        UC-11: Logout.
        Invalidates the session by blacklisting the provided Refresh Token.
        """
        try:
            refresh_token = request.data.get("refresh")
            token = RefreshToken(refresh_token)
            token.blacklist()
            return Response({"message": "Successfully logged out."}, status=status.HTTP_205_RESET_CONTENT)
        except Exception: 
            return Response({"error": "Invalid or expired token."}, status=status.HTTP_400_BAD_REQUEST)
        
@extend_schema_view(**ADMIN_NGO_VIEWSET_SCHEMAS)
class AdminIAMViewSet(viewsets.ModelViewSet):
    """
    SYSTEM ADMIN MODULE (SRS 3.4.2.2):
    Exclusive authority for EthioTrust System Administrators (Super-admins).
    Handles NGO registration, compliance locking, and system health monitoring.
    """
    queryset = NGO.objects.all().select_related('admin_user', 'onboarded_by')
    serializer_class = NGOSerializer
    
    # Security: Requires Superuser status and enforced MFA
    permission_classes = [permissions.IsAdminUser, IsMFAEnforced]

    # ==========================================
    # 1. NGO Onboarding (Institutional Registration)
    # ==========================================
    def perform_create(self, serializer):
        """
        Creates an NGO via NGOService.onboard_ngo.
        Elevates the assigned admin to 'Staff' and enforces platform MFA.
        """
        # The serializer internally invokes NGOService.onboard_ngo logic
        serializer.save()

    # ==========================================
    # 2. Automated Compliance (Policy Enforcement)
    # ==========================================

    @FORCE_COMPLIANCE_SCHEMA
    @action(detail=False, methods=['post'], url_path='run-compliance-check')
    def force_compliance_check(self, request):
        """
        UC-06: Midnight Policeman Logic.
        Identifies and locks NGOs that failed to submit required Proof of Disbursement (PoD).
        Typically runs via daily Cron Job, but can be manually triggered here.
        """
        lock_count = ComplianceService.run_daily_lock_check()
        
        return Response({
            "status": "success",
            "execution_time": request.now if hasattr(request, 'now') else None,
            "locked_ngos_count": lock_count,
            "message": f"Compliance check completed. {lock_count} organizations have been restricted due to policy violations."
        }, status=status.HTTP_200_OK)

    # ==========================================
    # 3. Governance & Control (Manual Override)
    # ==========================================
    @TOGGLE_NGO_LOCK_SCHEMA
    @action(detail=True, methods=['post'], url_path='toggle-lock')
    def toggle_ngo_lock(self, request, pk=None):
        """
        Manually locks or unlocks an NGO (Manual Override).
        Used for restoring access after an NGO fulfills pending documentation/compliance requirements.
        """
        ngo = self.get_object()
        current_status = ngo.is_locked
        
        ngo.is_locked = not current_status
        ngo.save(update_fields=['is_locked'])
        
        # Security Audit Log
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
        """
        Retrieves the audit history for a specific NGO (Registration, Bans, Staff changes).
        Endpoint reserved for governance and transparency reporting.
        """
        ngo = self.get_object()
        # Integration with AuditLog model for granular traceability (Future Implementation)
        return Response({"message": f"Audit trail for {ngo.ngo_name} is under development."})
    
@extend_schema_view(**NGO_STAFF_VIEWSET_SCHEMAS)
class NGOStaffViewSet(viewsets.ModelViewSet):
    """
    IAM Module: NGO Workforce & Governance (SRS 3.4.2.3).
    Handles administrative actions including Staffing, PBAC (Policy Based Access Control), 
    and Official Pardons within an NGO tenant.
    """
    queryset = NGOStaff.objects.all()
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['staff_role', 'is_active', 'can_approve']
    search_fields = ['user__full_name', 'user__phone_number']

    def get_serializer_class(self):
        """
        Dynamic serializer mapping based on the administrative action.
        """
        if self.action in ['grant_access', 'list_permissions']:
            return UserPermissionSerializer
        if self.action == 'manage_ngo':
            return NGOSerializer
        if self.action in ['blacklist_user', 'pardon_user']:
            return UserBlacklistSerializer
        return NGOStaffSerializer

    def get_permissions(self):
        """
        Admin-centric permission mapping:
        - List/Retrieve: Accessible by any authenticated staff member with clean identity.
        - Mutations (Hiring, Permissions, Pardons): Strictly reserved for NGO Admins.
        """
        base_guards = [permissions.IsAuthenticated(), IsIdentityClean(), IsMFAEnforced(), IsTenantMember()]
        
        # Actions strictly restricted to NGO Administrators
        admin_actions = [
            'create', 'update', 'partial_update', 'destroy', 
            'grant_access', 'blacklist_user', 'pardon_user'
        ]
        
        if self.action in admin_actions:
            return [*base_guards, IsNGOAdminOnly()]
            
        return base_guards

    def get_queryset(self):
        """
        Multi-tenant Isolation logic:
        Ensures users can only view staff members belonging to their specific NGO.
        Superusers maintain global visibility for system-wide auditing.
        """
        user = self.request.user
        if user.is_superuser:
            return NGOStaff.objects.all().select_related('user', 'ngo')
        return NGOStaff.objects.filter(ngo=user.ngo).select_related('user', 'ngo')

    # --- 1. Staff Management ---

    def perform_destroy(self, instance):
        """
        Demotes a staff member back to a normal user account before removal.
        Utilizes StaffService for secure status transition.
        """
        StaffService.demote_to_normal_user(
            admin_user=self.request.user, 
            staff_instance=instance
        )
        instance.delete()

    # --- 2. PBAC (Access Control) ---

    @GRANT_ACCESS_SCHEMA
    @action(detail=True, methods=['post'], url_path='grant-access')
    def grant_access(self, request, pk=None):
        """
        Assigns specific operational permissions to a staff member.
        Permissions are tracked by the granting administrator for auditing.
        """
        staff_member = self.get_object()
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            serializer.save(user=staff_member.user, granted_by=request.user)
            return Response({"message": f"Permissions successfully granted to {staff_member.user.full_name}."})
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # --- 3. Reputation & Pardon (Administrative Authority) ---

    @BLACKLIST_USER_SCHEMA
    @action(detail=False, methods=['post'], url_path='blacklist-user')
    def blacklist_user(self, request):
        """
        Allows an admin to locally blacklist a user from receiving services from the NGO.
        This action is logged for compliance and reputation tracking.
        """
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            try:
                target_user = User.objects.get(phone_number=serializer.validated_data['phone_number'])
                ReputationService.blacklist_user_locally(
                    reviewer=request.user,
                    target_user=target_user,
                    reason=serializer.validated_data['reason']
                )
                return Response({"message": "User has been successfully blacklisted by the organization."})
            except User.DoesNotExist:
                return Response({"error": "User with this phone number not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @PARDON_USER_SCHEMA
    @action(detail=False, methods=['post'], url_path='pardon-user')
    def pardon_user(self, request):
        """
        Official Pardon: Removes a user from the local NGO blacklist.
        This is a sensitive action reserved exclusively for NGO Administrators.
        """
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            phone = serializer.validated_data['phone_number']
            deleted, _ = NGOBlacklist.objects.filter(
                ngo=request.user.ngo, 
                user__phone_number=phone
            ).delete()
            
            if deleted:
                return Response({"message": "User has been successfully pardoned and removed from the blacklist."})
            return Response({"error": "User is not currently in the blacklist."}, status=status.HTTP_404_NOT_FOUND)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # --- 4. NGO Info ---

    @MANAGE_NGO_SCHEMA
    @action(detail=False, methods=['get', 'patch'], url_path='my-ngo')
    def manage_ngo(self, request):
        """
        Handles retrieval and partial updates of the NGO's institutional profile.
        """
        ngo = request.user.ngo
        if request.method == 'PATCH':
            serializer = self.get_serializer(ngo, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=status.HTTP_200_OK)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        return Response(self.get_serializer(ngo).data, status=status.HTTP_200_OK)
@extend_schema_view(**REPUTATION_VIEWSET_SCHEMAS)
class ReputationViewSet(viewsets.GenericViewSet):
    """
    IAM Module: Reputation & Trust Management (SRS 3.4.1).
    Centralized hub for front-line reviewers to report fraudulent activities.
    Ensures the EthioTrust ecosystem remains secure and free from malicious actors.
    """
    
    # Access restricted to authenticated tenant members with enforced MFA and clean identity status.
    permission_classes = [permissions.IsAuthenticated, IsMFAEnforced, IsIdentityClean, IsTenantMember]

    # ==========================================
    # 1. Reporting Logic (Fraud Prevention)
    # ==========================================
    @action(detail=False, methods=['post'], url_path='report-user')
    def report_and_blacklist(self, request):
        """
        UC-03: Fraud Prevention.
        Allows an NGO staff member (Reviewer) to report users for fraudulent activities.
        If a user is reported by 3 different organizations, a system-wide (Global Ban) is enforced.
        """
        serializer = UserBlacklistSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        reviewer = request.user
        target_phone = serializer.validated_data['phone_number']
        reason = serializer.validated_data.get('reason', "Repeated fraudulent campaign attempts.")

        try:
            target_user = User.objects.get(phone_number=target_phone)
            
            # ReputationService: Handles local blacklisting, increments report counts, 
            # and triggers Global Ban if the threshold is met.
            blacklist_count = ReputationService.blacklist_user_locally(
                reviewer=reviewer,
                target_user=target_user,
                reason=reason
            )

            is_globally_banned = not target_user.is_active
            message = f"User '{target_user.full_name}' has been added to the local blacklist."
            
            if is_globally_banned:
                message += f" User has been globally banned due to reports from {blacklist_count} different organizations."

            return Response({
                "status": "success",
                "message": message,
                "current_report_count": blacklist_count,
                "is_globally_banned": is_globally_banned
            }, status=status.HTTP_201_CREATED)

        except User.DoesNotExist:
            return Response({"error": "Target user not found."}, status=status.HTTP_404_NOT_FOUND)

    # ==========================================
    # 2. Blacklist Management (Inquiry)
    # ==========================================
    @action(detail=False, methods=['get'], url_path='my-blacklist')
    def list_ngo_blacklist(self, request):
        """
        Enables staff members to view the list of users blacklisted by their specific organization.
        Enforces Data Isolation: Users can only view records within their own NGO tenant.
        """
        blacklist = NGOBlacklist.objects.filter(
            ngo=request.user.ngo
        ).select_related('user', 'reviewer')
        
        # Mapping the results for a clean API response
        data = [{
            "user_name": item.user.full_name,
            "phone": item.user.phone_number,
            "reason": item.reason,
            "reported_by": item.reviewer.full_name,
            "created_at": item.created_at
        } for item in blacklist]

        return Response(data, status=status.HTTP_200_OK)