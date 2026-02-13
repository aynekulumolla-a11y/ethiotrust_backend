from rest_framework import serializers
from django.utils import timezone
from .models import NGO, NGOStaff, Permission, UserPermission
from django.contrib.auth import get_user_model
from django.db import transaction
from campaigns.models import CampaignCategory
from core import constants as C
from .validators import (
    validate_ethiopian_phone, 
    validate_chapa_bank_account, 
    validate_password_strength,
    validate_ngo_name_rules,
    validate_fayda_id_format
)


User = get_user_model()




User = get_user_model()

class NGOSerializer(serializers.ModelSerializer):
    """
    Serializer for NGO Institutional Onboarding.
    Handles the registration of legal entities and links them to a Head Admin
    via phone number lookup, ensuring multi-tenant data isolation.
    """

    # --- Read-Only System Fields ---
    ngo_id = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()
    is_locked = serializers.ReadOnlyField()
    activated_at = serializers.ReadOnlyField()
    onboarded_by = serializers.StringRelatedField(read_only=True)

    # --- Identity Lookup & Validation ---
    # Look up the Head Admin by phone number instead of internal database ID
    admin_user = serializers.SlugRelatedField(
        slug_field='phone_number',
        queryset=User.objects.all(),
        help_text="Identify the NGO Head Admin using their registered phone number."
    )

    # Slug reference for sector categories (e.g., 'Medical', 'Education')
    supported_sectors = serializers.SlugRelatedField(
        many=True,
        queryset=CampaignCategory.objects.all(),
        slug_field='category_name'
    )

    class Meta:
        model = NGO
        fields = [
            'ngo_id', 'uuid', 'ngo_name', 'license_number', 
            'acso_certificate', 'bank_account_chapa', 'supported_sectors',
            'is_locked', 'office_address', 'admin_user', 'onboarded_by', 'activated_at'
        ]

    def validate_supported_sectors(self, values):
        """Ensure at least one sector is assigned to the NGO for compliance."""
        if not values:
            raise serializers.ValidationError("An NGO must be linked to at least one supported sector.")
        return values

    def validate(self, data):
        """
        Business Logic Validation for NGO Onboarding.
        Ensures audit transparency and prevents multi-tenant conflicts.
        """
        admin_user = data.get('admin_user')
        # Retrieve the Super-Admin performing the onboarding from the request context
        onboarded_by = self.context['request'].user

        # Rule 1: Separation of Duties - Super-Admin cannot be the Head Admin of the NGO
        if admin_user == onboarded_by:
            raise serializers.ValidationError({
                "admin_user": "For audit transparency, the Super-Admin cannot be assigned as the NGO Head Admin."
            })

        # Rule 2: Single Affiliation - A User can only be linked to one NGO
        if admin_user.ngo is not None:
            raise serializers.ValidationError({
                "admin_user": f"This user is already affiliated with '{admin_user.ngo.ngo_name}'."
            })

        return data

    @transaction.atomic
    def create(self, validated_data):
        """
        Triggers the NGOService to handle complex multi-table creation 
        and staff role elevation in a single transaction.
        """
        from .services import NGOService
        onboarded_by = self.context['request'].user
        return NGOService.onboard_ngo(onboarded_by, validated_data)
class UserSerializer(serializers.ModelSerializer):
    """
    Unified User Serializer - Updated with Password Confirmation.
    """
    password = serializers.CharField(
        write_only=True, 
        required=False, 
        validators=[validate_password_strength],
        style={'input_type': 'password'}
    )
    
    # አዲስ የተጨመረ - Password Confirmation field
    password_confirm = serializers.CharField(
        write_only=True, 
        required=False, 
        style={'input_type': 'password'}
    )

    phone_number = serializers.CharField(
        validators=[validate_ethiopian_phone],
        required=False
    )

    user_id = serializers.ReadOnlyField()
    trust_level = serializers.ReadOnlyField()
    fayda_status = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()

    class Meta:
        model = User
        fields = [
            'user_id', 'uuid', 'full_name', 'phone_number', 'email',
            'auth_provider', 'social_id', 'trust_level', 'fayda_status',
            'is_staff', 'ngo', 'password', 'password_confirm', 'mfa_enabled'
        ]

    def validate(self, data):
        """Cross-Field Identity Validation + Password Match Check"""
        auth_provider = data.get('auth_provider', C.AUTH_PROVIDERS['LOCAL'])

        if auth_provider == C.AUTH_PROVIDERS['LOCAL']:
            # 1. መጀመሪያ ፊልዶቹ መኖራቸውን እናረጋግጣለን
            password = data.get('password')
            password_confirm = data.get('password_confirm')
            
            if not data.get('phone_number'):
                raise serializers.ValidationError({"phone_number": "Phone number is required for local accounts."})
            if not password:
                raise serializers.ValidationError({"password": "Password is required for local accounts."})
            
            # 2. የፓስዎርድ መመሳሰል ቼክ (The Confirmation Logic)
            if password != password_confirm:
                raise serializers.ValidationError({
                    "password_confirm": "Passwords do not match. Please ensure both fields are identical."
                })
        
        elif auth_provider in [C.AUTH_PROVIDERS['GOOGLE'], C.AUTH_PROVIDERS['FACEBOOK']]:
            if not data.get('social_id'):
                raise serializers.ValidationError({"social_id": "Social ID is required for third-party auth."})
        
        return data

    @transaction.atomic
    def create(self, validated_data):
        # password_confirm ን እናስወግዳለን (ወደ User.objects.create እንዳይላክ)
        validated_data.pop('password_confirm', None)
        
        password = validated_data.pop('password', None)
        validated_data['trust_level'] = C.TRUST_LEVELS['BASIC']
        
        user = User.objects.create(**validated_data)
        
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        
        user.save()
        return user
class FaydaVerificationSerializer(serializers.Serializer):
    """
    Serializer for UC-01: Upgrade to Trust Level 2.
    Links the platform account to the National ID (Fayda) API.
    Uses centralized validation for identity consistency.
    """
    # Simply link the validator from validators.py
    fayda_id = serializers.CharField(
        required=True, 
        validators=[validate_fayda_id_format]
    )
    
    # This name will be cross-checked with the Fayda API record in the service layer
    full_name = serializers.CharField(required=True)

class NGOStaffSerializer(serializers.ModelSerializer):
    """
    Serializer for NGO_STAFF - Section 3.4.2.3 & UC-02.
    Handles institutional linkage between a User and an NGO with 
    automated field population and multi-tenant security checks.
    """
    user = serializers.SlugRelatedField(
        queryset=User.objects.all(),
        slug_field='phone_number',
        help_text="The registered phone number of the user to be added as staff."
    )
    # --- Read-Only Fields (Populated by Backend) ---
    staff_id = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()
    
    # NGO is automatically linked to the logged-in Admin's organization
    ngo = serializers.PrimaryKeyRelatedField(read_only=True)
    
    # Track who performed the onboarding for audit purposes
    onboarded_by = serializers.PrimaryKeyRelatedField(read_only=True)
    
    # Readable display fields for API responses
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
        Business Logic Validation for NGO Staff Onboarding.
        Ensures organizational integrity and prevents illegal data linkage.
        """
        request = self.context.get('request')
        admin_user = request.user
        target_user = data.get('user')
        
        # 1. Authorization: Ensure the requester is a verified NGO Head Admin
        if not admin_user.ngo:
            raise serializers.ValidationError(
                "Authorization Error: You must be a Head Admin linked to an NGO to perform this action."
            )

        # 2. Conflict of Interest: Prevent admins from onboarding themselves
        if target_user == admin_user:
            raise serializers.ValidationError({
                "user": "Constraint Error: An admin cannot onboard themselves as a staff member."
            })

        # 3. Data Integrity: Prevent duplicate staffing for the same NGO
        if NGOStaff.objects.filter(ngo=admin_user.ngo, user=target_user).exists():
            raise serializers.ValidationError(
                "Integrity Error: This user is already an active staff member of your organization."
            )

        return data



    @transaction.atomic
    def create(self, validated_data):
        from .services import StaffService
        admin_user = self.context['request'].user
        target_user = validated_data.pop('user')
        role = validated_data.get('staff_role')
        
        # ሰርቪሱ 'can_approve' እንዲጠቀም ዳታውን እናልፋለን
        if role == C.ROLES['REVIEWER']:
            can_approve = validated_data.get('can_approve', False)
        else:
            can_approve = False
        
        staff, message = StaffService.add_staff(
            admin_user=admin_user, 
            target_user=target_user, 
            role=role,
            can_approve=can_approve
        )
        
        if not staff:
            raise serializers.ValidationError({"detail": message})
            
        return staff

    @transaction.atomic
    def update(self, instance, validated_data):
        """
        Handles updates such as status changes or permission revokes.
        Ensures audit trails are maintained via the service layer.
        """
        from .services import StaffService
        
        admin_user = self.context['request'].user
        is_active = validated_data.get('is_active', instance.is_active)
        
        # Verify status change through StaffService
        success, message = StaffService.update_staff_status(
            admin_user=admin_user, 
            instance=instance, 
            is_active=is_active
        )
        
        if not success:
            raise serializers.ValidationError({"detail": message})
            
        return super().update(instance, validated_data)
class PermissionSerializer(serializers.ModelSerializer):
    """
    Permission Serializer - Section 3.4.2.4
    Handles granular access control codes for PBAC (Permission-Based Access Control).
    Used for listing available actions and auditing permissions.
    """

    # --- Read-Only Fields ---
    permission_id = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()

    class Meta:
        model = Permission
        fields = [
            'permission_id', 
            'uuid', 
            'permission_name', 
            'description', 
            'module_tag'
        ]

    # --- Validations ---

    def validate_permission_name(self, value):
        """Ensure the permission name is uppercase for system consistency (e.g., CAN_APPROVE)."""
        return value.upper()

    def validate_module_tag(self, value):
        """
        Validates the module categorization from SRS Section 2.3.
        Common tags: CMM (Campaign), PFM (Payment), IAM (Identity).
        """
        valid_tags = ['CMM', 'PFM', 'IAM', 'ADM'] # SRS-based modules
        if value.upper() not in valid_tags:
            # Note: We don't raise error, just normalize it, 
            # but for strictness, we can keep it as is.
            pass
        return value.upper()
class UserPermissionSerializer(serializers.ModelSerializer):
    """
    UserPermission Serializer - Section 3.4.2.5
    The Bridge: Connects users to specific permissions with audit tracking.
    """
    
    # --- Read-Only Info for the UI ---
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
        read_only_fields = ['uuid', 'created_at']

    def validate(self, data):
        """
        Maintains initial validation logic.
        """
        user = data.get('user')
        permission = data.get('permission')
        granted_by = data.get('granted_by')

        if UserPermission.objects.filter(user=user, permission=permission).exists():
            raise serializers.ValidationError({"permission": "This user already has this permission."})

        return data

    @transaction.atomic
    def create(self, validated_data):
        """
        NEW: Overriding create to use the robust logic in PermissionService.
        """
        from .services import PermissionService
        
    
        granted_by = self.context['request'].user
        target_user = validated_data.get('user')
        permission_obj = validated_data.get('permission')

        
        success, message = PermissionService.grant_permission(
            granted_by=granted_by,
            target_user=target_user,
            permission_name=permission_obj.permission_name
        )

        if not success:
            raise serializers.ValidationError({"detail": message})

        
        return UserPermission.objects.get(user=target_user, permission=permission_obj)
class UserBlacklistSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    reason = serializers.CharField(min_length=10)

    def validate_user_id(self, value):
        if not User.objects.filter(id=value).exists():
            raise serializers.ValidationError("ተጠቃሚው በሲስተሙ ውስጥ የለም።")
        return value