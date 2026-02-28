from rest_framework import serializers
from django.utils import timezone
from .models import NGO, NGOStaff, Permission, UserPermission
from .services import IdentityVerificationService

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
    ngo_name = serializers.CharField(validators=[validate_ngo_name_rules])
    bank_account_chapa = serializers.CharField(validators=[validate_chapa_bank_account])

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
    Unified User Serializer - Updated for IdentityVerificationService integration.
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
            'auth_provider', 'social_id', 'trust_level', 'fayda_status','fayda_id',
            'is_staff', 'ngo', 'password', 'password_confirm', 'mfa_enabled'
        ]
        
        # --- ይህች ናት የተጨመረችው ክፍል ---
        extra_kwargs = {
            'email': {'validators': []}, 
            'phone_number': {'validators': []}
        }

    def validate(self, data):
        """Cross-Field Validation: ለአዲስ ምዝገባ እና ለ Update የተለየ ቼክ ያደርጋል።"""
        auth_provider = data.get('auth_provider', C.AUTH_PROVIDERS.get('LOCAL', 'local'))
        
        # 'self.instance' ካለ ተጠቃሚው ቀድሞ አለ ማለት ነው (PATCH/Update)
        is_update = self.instance is not None

        # 1. ለ LOCAL Auth የሚደረግ ቼክ
        if auth_provider == C.AUTH_PROVIDERS.get('LOCAL', 'local'):
            # አዲስ ምዝገባ (Create) ከሆነ ብቻ እነዚህን ግዴታ እናደርጋለን
            if not is_update:
                password = data.get('password')
                password_confirm = data.get('password_confirm')
                
                if not data.get('phone_number'):
                    raise serializers.ValidationError({"phone_number": "ስልክ ቁጥር ለኖርማል አካውንት ግዴታ ነው።"})
                if not password:
                    raise serializers.ValidationError({"password": "የይለፍ ቃል ግዴታ ነው።"})
                
                # የይለፍ ቃል ማረጋገጫ
                if password != password_confirm:
                    raise serializers.ValidationError({
                        "password_confirm": "የሰጡት ሁለቱ የይለፍ ቃላት አይመሳሰሉም።"
                    })
            
            # ለ Update (PATCH) ከሆነ ግን ስልክ ቁጥር ወይም ፓስወርድ ባይላክም ዝም ይላል

        # 2. ለ Social Auth የሚደረግ ቼክ
        elif auth_provider in [C.AUTH_PROVIDERS.get('GOOGLE'), C.AUTH_PROVIDERS.get('FACEBOOK')]:
            # ለሶሻል አካውንት social_id ሁልጊዜ (ምዝገባም ቢሆን) ያስፈልጋል
            if not is_update and not data.get('social_id'):
                raise serializers.ValidationError({"social_id": "Social ID is required for third-party auth."})
        
        return data
    @transaction.atomic
    def create(self, validated_data):
        """
        Refactored: Uses IdentityVerificationService for registration.
        This triggers automated Email OTP and Trust Level setup.
        """
        
        # password_confirm ለ User model ስለማያስፈልግ እናስወግዳለን
        validated_data.pop('password_confirm', None)
        
        # ምዝገባውን ለሰርቪሱ እንሰጣለን
        return IdentityVerificationService.register_local_user(validated_data)
class FaydaVerificationSerializer(serializers.Serializer):
    """
    Serializer for UC-01: Fayda Identity Linkage.
    ተጠቃሚው FIN ቁጥሩን ብቻ ነው የሚሰጠው።
    """
    fayda_id = serializers.CharField(
        required=True, 
        validators=[validate_fayda_id_format],
        help_text="የፋይዳ መታወቂያ ቁጥርዎን (FIN) ያስገቡ።"
    )

    # ማሳሰቢያ፡ full_name እዚህ አያስፈልግም፣ ከ User Instance ራሳችን እንወስደዋለን።
    
class NGOStaffSerializer(serializers.ModelSerializer):
    """
    Serializer for NGO_STAFF - Section 3.4.2.3 & UC-02.
    """
    user = serializers.SlugRelatedField(
        queryset=User.objects.all(),
        slug_field='phone_number',
        help_text="ሰራተኛ ሆኖ የሚመደበው ሰው የተመዘገበ ስልክ ቁጥር።"
    )
    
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
        መሰረታዊ የዳታ ትክክለኛነት ፍተሻ።
        ጥልቅ የቢዝነስ ህጎች (Tenant Isolation) በሰርቪሱ ይያዛሉ።
        """
        request = self.context.get('request')
        admin_user = request.user
        target_user = data.get('user')
        
        # 1. Authorization: ሪኩዌስት ያደረገው ሰው የ NGO አድሚን መሆኑን ማረጋገጥ
        if not admin_user.ngo:
            raise serializers.ValidationError("ይህንን እርምጃ ለመፈጸም የ NGO አስተዳዳሪ መሆን አለብዎት።")

        # 2. Conflict of Interest: አድሚኑ ራሱን መቅጠር አይችልም
        if target_user == admin_user:
            raise serializers.ValidationError({"user": "አስተዳዳሪው ራሱን እንደ ሰራተኛ መመዝገብ አይችልም።"})

        return data

    @transaction.atomic
    def create(self, validated_data):
        from .services import StaffService
        
        # ሎጂኩን እዚህ ጋር አንጻፈውም፣ ዳታውን ብቻ እናዘጋጃለን
        admin_user = self.context['request'].user
        target_user = validated_data.pop('user')
        
        # ሁሉንም ዳታ (role እና can_approve ጨምሮ) ለሰርቪሱ እንሰጣለን
        return StaffService.add_staff(
            admin_user=admin_user, 
            target_user=target_user, 
            staff_data=validated_data # የ can_approve እና role እዚህ ውስጥ አሉ
        )

    @transaction.atomic
    def update(self, instance, validated_data):
        """
        Handles status updates (Active/Deactive) via StaffService.
        """
        from .services import StaffService
        admin_user = self.context['request'].user
        is_active = validated_data.get('is_active', instance.is_active)
        
        # ሰርቪሱ Tenant mismatch ካለ PermissionDeniedError ይወረውራል
        StaffService.update_staff_status(
            admin_user=admin_user, 
            staff_instance=instance, 
            is_active=is_active
        )
            
        # ዳታውን በኖርማል መንገድ ሴቭ ያደርገዋል
        return super().update(instance, validated_data)
class PermissionSerializer(serializers.ModelSerializer):
    permission_id = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()

    class Meta:
        model = Permission
        fields = ['permission_id', 'uuid', 'permission_name', 'description', 'module_tag']

    def validate_permission_name(self, value):
        return value.upper()

    def validate_module_tag(self, value):
        # SRS-based modules: CMM (Campaign), PFM (Payment), IAM (Identity), ADM (Admin)
        tag = value.upper()
        if tag not in ['CMM', 'PFM', 'IAM', 'ADM']:
            raise serializers.ValidationError("ትክክለኛ ያልሆነ የሞጁል መለያ (Module Tag)።")
        return tag
class UserPermissionSerializer(serializers.ModelSerializer):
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
        from .services import PermissionService
        
        granted_by = self.context['request'].user
        target_user = validated_data.get('user')
        permission_obj = validated_data.get('permission')

        # ሰርቪሱ ራሱ PermissionDeniedError (Tenant mismatch ካለ) 
        # ወይም ComplianceError (Duplicate ከሆነ) ይወረውራል።
        PermissionService.grant_permission(
            granted_by=granted_by,
            target_user=target_user,
            permission_name=permission_obj.permission_name
        )
        
        # ስኬታማ ከሆነ የተፈጠረውን ሪከርድ እንመልሳለን
        return UserPermission.objects.get(user=target_user, permission=permission_obj)
class UserBlacklistSerializer(serializers.Serializer):
    phone_number = serializers.CharField() # በ ID ፋንታ በስልክ ቁጥር ቢሆን ይሻላል
    reason = serializers.CharField(min_length=10)

    def validate_phone_number(self, value):
        if not User.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError("ተጠቃሚው በሲስተሙ ውስጥ የለም።")
        return value

    # ማሳሰቢያ፡ ይህ Serializer ቪው (View) ላይ ReputationService.blacklist_user_locally 
    # የሚለውን ሰርቪስ ለመጥራት ያገለግላል።