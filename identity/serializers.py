"""
Identity Serializers for the EthioTrust Platform.

Handles data validation and transformation for Users, NGOs, and Permissions.
Integrates with IdentityVerificationService for Fayda ID validation and 
custom validators for business logic compliance.
"""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

# Core and Constants
from core import constants as C

# Related Module Models
from campaigns.models import CampaignCategory

# Local Module Models
from .models import (
    NGO, 
    NGOStaff, 
    Permission, 
    UserPermission,
    NGOBlacklist,
    GlobalFaydaBlacklist
)

# Services & Logic
from .services import IdentityVerificationService, NGOService, PermissionService,  StaffService
# Custom Business Logic Validators
from .validators import (
    validate_international_phone,
    validate_chapa_bank_account, 
    validate_password_strength,
    validate_ngo_name_rules,
    validate_fayda_id_format
)

User = get_user_model()


class NGOSerializer(serializers.ModelSerializer):
    """
    Serializer for NGO Institutional Onboarding.
    Handles the registration of legal entities and links them to a Head Admin
    via email lookup, ensuring multi-tenant data isolation.
    """

    # --- Read-Only System Fields ---
    ngo_id = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()
    is_locked = serializers.ReadOnlyField()
    activated_at = serializers.ReadOnlyField()
    onboarded_by = serializers.StringRelatedField(read_only=True)
    
    # Validation linked to custom rules in validators.py
    ngo_name = serializers.CharField(validators=[validate_ngo_name_rules])
    bank_account_chapa = serializers.CharField(validators=[validate_chapa_bank_account])

    # --- Identity Lookup & Validation ---
    # Identifies the NGO Head Admin using their registered email address
    admin_user = serializers.SlugRelatedField(
        slug_field='email',
        queryset=User.objects.all(),
        help_text="Identify the NGO Head Admin by their registered email address."
    )
    
    # Slug reference for sector categories (e.g., 'Medical', 'Education')
    supported_sectors = serializers.SlugRelatedField(
        many=True,
        queryset=CampaignCategory.objects.all(),
        slug_field='name'
    )

    class Meta:
        model = NGO
        fields = [
            'ngo_id', 'uuid', 'ngo_name', 'license_number', 
            'acso_certificate', 'bank_account_chapa', 'supported_sectors',
            'is_locked', 'office_address', 'admin_user', 'onboarded_by', 'activated_at'
        ]

    def validate_supported_sectors(self, values):
        """
        Compliance check: Ensure at least one sector is assigned to the NGO.
        """
        if not values:
            raise serializers.ValidationError(
                "An NGO must be linked to at least one supported sector."
            )
        return values

    def validate(self, data):
        """
        Business Logic Validation for NGO Onboarding.
        Enforces separation of duties and administrative transparency.
        """
        admin_user = data.get('admin_user')
        # Identify the Super-Admin executing the request
        onboarded_by = self.context['request'].user

        # Rule 1: Separation of Duties 
        # Prevents a Super-Admin from assigning themselves as an NGO Head Admin
        if admin_user == onboarded_by:
            raise serializers.ValidationError({
                "admin_user": "For audit transparency, the Super-Admin cannot be assigned as the NGO Head Admin."
            })

        # Rule 2: Single Affiliation 
        # (Placeholder for existing service-level logic)

        return data

    @transaction.atomic
    def create(self, validated_data):
        """
        Executes the NGO onboarding process via NGOService.
        Handles multi-table synchronization within a single transaction.
        """
        onboarded_by = self.context['request'].user
        return NGOService.onboard_ngo(onboarded_by, validated_data)
class UserSerializer(serializers.ModelSerializer):
    """
    Unified User Serializer - Integrated with IdentityVerificationService.
    Handles standard registration, social authentication, and profile updates.
    """
    password = serializers.CharField(
        write_only=True, 
        required=False, 
        validators=[validate_password_strength],
        style={'input_type': 'password'}
    )
    
    password_confirm = serializers.CharField(
        write_only=True, 
        required=False, 
        style={'input_type': 'password'}
    )

    phone_number = serializers.CharField(
        validators=[validate_international_phone],
        required=False,
    )

    # Read-only fields managed by the system
    user_id = serializers.ReadOnlyField()
    trust_level = serializers.ReadOnlyField()
    fayda_status = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()

    class Meta:
        model = User
        fields = [
            'user_id', 'uuid', 'full_name', 'phone_number', 'email',
            'auth_provider', 'social_id', 'trust_level', 'fayda_status', 'fayda_id',
            'is_staff', 'ngo', 'password', 'password_confirm', 'mfa_enabled'
        ]
        
        # Override default model-level validators to allow custom cross-field logic
        extra_kwargs = {
            'email': {'validators': []}, 
            'phone_number': {'validators': []}
        }

    def validate(self, data):
        """
        Cross-Field Validation: Distinguishes between new registrations and profile updates.
        """
        auth_provider = data.get('auth_provider', C.AUTH_PROVIDERS.get('LOCAL', 'local'))
        
        # Check if this is an update (PATCH/PUT) or a new registration
        is_update = self.instance is not None

        # 1. LOCAL Authentication Logic
        if auth_provider == C.AUTH_PROVIDERS.get('LOCAL', 'local'):
            # Mandatory checks for new registration (Create)
            if not is_update:
                password = data.get('password')
                password_confirm = data.get('password_confirm')
                
                if not data.get('email'):
                    raise serializers.ValidationError({"email": "Email is required for registration."})
                if not password:
                    raise serializers.ValidationError({"password": "Password is required for registration."})
                
                # Password confirmation check
                if password != password_confirm:
                    raise serializers.ValidationError({
                        "password_confirm": "The two password fields do not match."
                    })
            
            # During an Update (PATCH), password/phone presence is optional

        # 2. Social Authentication Logic (Google/Facebook)
        elif auth_provider in [C.AUTH_PROVIDERS.get('GOOGLE'), C.AUTH_PROVIDERS.get('FACEBOOK')]:
            # Social ID is mandatory for new third-party accounts
            if not is_update and not data.get('social_id'):
                raise serializers.ValidationError({
                    "social_id": "Social ID is required for third-party authentication."
                })
        
        return data

    @transaction.atomic
    def create(self, validated_data):
        """
        Delegates user registration to IdentityVerificationService.
        Triggers automated Trust Level initialization and security flows.
        """
        # Remove confirmation field before passing to the service
        validated_data.pop('password_confirm', None)
        
        return IdentityVerificationService.register_local_user(validated_data)
    
class VerifyEmailSerializer(serializers.Serializer):
   email = serializers.EmailField(help_text="user@example.com")
   otp = serializers.CharField(max_length=6, help_text="123456")

class ResendOTPSerializer(serializers.Serializer):
    email = serializers.EmailField(help_text="user@example.com")

class SocialAuthSerializer(serializers.Serializer):
    PROVIDER_CHOICES = (
        ('google', 'Google'),
        ('facebook', 'Facebook'),
    )
    provider = serializers.ChoiceField(choices=PROVIDER_CHOICES, help_text="google or facebook")
    token = serializers.CharField(help_text="ID Token from Google/Facebook SDK")

class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(help_text="user@example.com")
    password = serializers.CharField(style={'input_type': 'password'}, help_text="Your secret password")

class VerifyMFASerializer(serializers.Serializer):
    email = serializers.EmailField(help_text="user@example.com")
    code = serializers.CharField(max_length=6, help_text="6-digit MFA code")



class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField(help_text="Registered email address")

class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField(help_text="Registered email address")
    otp = serializers.CharField(max_length=6, help_text="6-digit recovery code")
    new_password = serializers.CharField(style={'input_type': 'password'}, min_length=8)

class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(style={'input_type': 'password'})
    new_password = serializers.CharField(style={'input_type': 'password'}, min_length=8)

class ToggleMFASerializer(serializers.Serializer):
    MFA_TYPES = (('EMAIL', 'Email'), ('TOTP', 'App-based (TOTP)'))
    
    enable = serializers.BooleanField(default=True, help_text="True to enable, False to disable")
    mfa_type = serializers.ChoiceField(choices=MFA_TYPES, default='EMAIL')
    verification_code = serializers.CharField(
        required=False, 
        help_text="Required when disabling or switching MFA methods"
    )

class ConfirmMFASetupSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=6, help_text="The 6-digit code from your Email or Authenticator App")

class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(help_text="The refresh token to be blacklisted")
class FaydaVerificationSerializer(serializers.Serializer):
    """
    Serializer for UC-01: Fayda Identity Linkage.
    """
    fayda_id = serializers.CharField(
        required=True, 
        validators=[validate_fayda_id_format],
        help_text="Enter your fayda ID number (FIN)"
    )
    
class NGOStaffSerializer(serializers.ModelSerializer):
    """
    Serializer for NGO_STAFF - Section 3.4.2.3 & UC-02.
    Links a User identity to an NGO with specific institutional roles.
    """
    user = serializers.SlugRelatedField(
        queryset=User.objects.all(),
        slug_field='email',
        help_text="The email address of the person to be assigned as staff."
    )
    
    # Read-only metadata
    staff_id = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()
    ngo = serializers.PrimaryKeyRelatedField(read_only=True)
    onboarded_by = serializers.PrimaryKeyRelatedField(read_only=True)
    user_full_name = serializers.ReadOnlyField(source='user.full_name')
    ngo_name = serializers.ReadOnlyField(source='ngo.ngo_name')

    class Meta:
        model = NGOStaff
        fields = [
            'staff_id', 'uuid', 'ngo', 'ngo_name', 'user', 'user_full_name',
            'staff_role', 'can_approve', 'onboarded_by', 'is_active'
        ]

    def validate(self, data):
        """
        Basic data integrity checks. 
        Deep business rules (e.g., Tenant Isolation) are delegated to StaffService.
        """
        request = self.context.get('request')
        admin_user = request.user
        target_user = data.get('user')
        
        # 1. Authorization: Ensure the requester is an NGO Admin
        if not admin_user.ngo:
            raise serializers.ValidationError(
                "You must be an NGO Administrator to perform this action."
            )

        # 2. Conflict of Interest: An admin cannot hire themselves as staff
        if target_user == admin_user:
            raise serializers.ValidationError(
                {"user": "The administrator cannot register themselves as a staff member."}
            )

        return data

    @transaction.atomic
    def create(self, validated_data):
        """
        Prepares data for the StaffService to handle multi-table linkage.
        """
        from .services import StaffService
        
        admin_user = self.context['request'].user
        target_user = validated_data.pop('user')
        
        # Passes role and permission data to the service for final processing
        return StaffService.add_staff(
            admin_user=admin_user, 
            target_user=target_user, 
            staff_data=validated_data 
        )

    @transaction.atomic
    def update(self, instance, validated_data):
        """
        Handles staff status updates (Active/Deactive) via StaffService.
        Ensures tenant boundaries are respected during updates.
        """
        admin_user = self.context['request'].user
        is_active = validated_data.get('is_active', instance.is_active)
        
        # StaffService raises PermissionDeniedError if tenant mismatch occurs
        StaffService.update_staff_status(
            admin_user=admin_user, 
            staff_instance=instance, 
            is_active=is_active
        )
            
        return super().update(instance, validated_data)
class PermissionSerializer(serializers.ModelSerializer):
    """
    Serializer for granular system permissions.
    Standardizes permission naming and module tagging.
    """
    permission_id = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()

    class Meta:
        model = Permission
        fields = ['permission_id', 'uuid', 'permission_name', 'description', 'module_tag']

    def validate_permission_name(self, value):
        """Ensure permission names are stored in uppercase for consistency."""
        return value.upper()

    def validate_module_tag(self, value):
        """
        Validates the module categorization based on SRS documentation.
        Supported Tags: CMM (Campaign), PFM (Payment), IAM (Identity), ADM (Admin).
        """
        tag = value.upper()
        valid_tags = ['CMM', 'PFM', 'IAM', 'ADM']
        if tag not in valid_tags:
            raise serializers.ValidationError(
                f"Invalid Module Tag. Supported tags are: {', '.join(valid_tags)}"
            )
        return tag


class UserPermissionSerializer(serializers.ModelSerializer):
    """
    Serializer for assigning specific permissions to users.
    Delegates security and tenant-isolation checks to PermissionService.
    """
    uuid = serializers.ReadOnlyField()
    permission_name = serializers.ReadOnlyField(source='permission.permission_name')
    module_tag = serializers.ReadOnlyField(source='permission.module_tag')
    user_full_name = serializers.ReadOnlyField(source='user.full_name')
    granted_by_name = serializers.ReadOnlyField(source='granted_by.full_name')

    class Meta:
        model = UserPermission
        fields = [
            'uuid', 'user', 'user_full_name', 'permission', 
            'permission_name', 'module_tag', 'granted_by', 
            'granted_by_name', 'created_at'
        ]
        read_only_fields = ['uuid', 'created_at', 'granted_by']

    @transaction.atomic
    def create(self, validated_data):
        """
        Facilitates permission granting via PermissionService.
        Handles automated auditing and cross-table synchronization.
        """
        
        
        granted_by = self.context['request'].user
        target_user = validated_data.get('user')
        permission_obj = validated_data.get('permission')

        # PermissionService handles Tenant Isolation and Duplicate checks
        PermissionService.grant_permission(
            granted_by=granted_by,
            target_user=target_user,
            permission_name=permission_obj.permission_name
        )
        
        return UserPermission.objects.get(user=target_user, permission=permission_obj)


class UserBlacklistSerializer(serializers.Serializer):
    """
    Non-Model Serializer for the Blacklist process.
    Identifies targets via phone number for administrative convenience.
    """
    phone_number = serializers.CharField()
    reason = serializers.CharField(min_length=10)

    def validate_phone_number(self, value):
        """Check if the user exists in the system before attempting to blacklist."""
        if not User.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError("User not found in the system.")
        return value

    