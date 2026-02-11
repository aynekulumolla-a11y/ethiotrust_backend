from rest_framework import serializers
from django.utils import timezone
from .models import NGO, NGOStaff
from django.contrib.auth import get_user_model
from django.db import transaction
from campaigns.models import CampaignCategory


User = get_user_model()

class NGOSerializer(serializers.ModelSerializer):
    """
    NGO Serializer - Based on EthioTrust Specification (Chapters 1-5).
    Handles institutional onboarding, multi-tenant isolation, 
    and compliance with the 30-day PoD hard-lock logic.
    """

    # --- Read-Only Fields (Section 3.4.2.2 & 5.1.2) ---
    # These fields are managed by the system and cannot be altered via API
    ngo_id = serializers.ReadOnlyField()
    is_locked = serializers.ReadOnlyField()  # Controlled by PoD Compliance Monitor (FR-2.4)
    uuid = serializers.ReadOnlyField()
    activated_at = serializers.ReadOnlyField()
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

    # --- Field Level Validations ---
    def validate_supported_sectors(self, values):
        """Ensure at least one sector is assigned."""
        if not values:
            raise serializers.ValidationError(
                "An NGO must be linked to at least one supported sector."
            )
        return values

    def validate_bank_account_chapa(self, value):
        """
        Validation for Section 1.4 & 4.2-B.
        Ensures the bank account is valid for the instant 95/5 split execution.
        """
        if not value or not value.isdigit():
            raise serializers.ValidationError(
                "A valid numeric bank account is required for Chapa 95/5 split execution."
            )
        if len(value) < 10:
            raise serializers.ValidationError("Bank account number is too short.")
        return value

    def validate_ngo_name(self, value):
        """Validation for Section 3.4.2.2: Name length requirement."""
        if len(value) < 3:
            raise serializers.ValidationError("Official NGO name must be at least 3 characters long.")
        return value

    # --- Object Level Validation (Cross-field Logic) ---

    def validate(self, data):
        """
        Implements Business Logic from Section 3.4.2.2 & 5.1.2-B.
        Ensures institutional stewardship and audit transparency.
        """
        admin_user = data.get('admin_user')
        onboarded_by = data.get('onboarded_by')

        # Rule: Audit Transparency - The onboarder and the head admin must be different
        if admin_user == onboarded_by:
            raise serializers.ValidationError({
                "admin_user": "For audit transparency, the Head Admin cannot be the same person as the Super-Admin who onboarded the NGO."
            })

        # Rule: Institutional Role Check - Head Admin must have 'is_staff' status
        if admin_user and not admin_user.is_staff:
            raise serializers.ValidationError({
                "admin_user": "The assigned NGO representative must have system-level staff status."
            })

        return data

    def create(self, validated_data):
        """
        Finalizes the onboarding process (Section 3.4.2.2).
        Automatically records the activation timestamp upon creation.
        """
        supported_sectors = validated_data.pop('supported_sectors', [])
        validated_data['activated_at'] = timezone.now()
        
        ngo = NGO.objects.create(**validated_data)
        
        # Now link the sectors from the campaigns app
        ngo.supported_sectors.set(supported_sectors)
        
        return ngo

class UserSerializer(serializers.ModelSerializer):
    """
    Unified User Serializer - Section 3.4.2.1
    Handles multiple registration flows (Local & Social) and implements 
    Progressive KYC (Trust Level 1 to Level 2).
    """

    # --- Write-Only Fields (Security) ---
    password = serializers.CharField(
        write_only=True, 
        required=False, 
        style={'input_type': 'password'}
    )

    # --- Read-Only Fields (Integrity) ---
    # Users cannot manually upgrade their trust level or status
    user_id = serializers.ReadOnlyField()
    trust_level = serializers.ReadOnlyField()
    fayda_status = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()

    class Meta:
        model = User
        fields = [
            'user_id', 'uuid', 'full_name', 'phone_number', 'email',
            'auth_provider', 'social_id', 'trust_level', 'fayda_status',
            'is_staff', 'ngo', 'password','mfa_enabled'
        ]

    def validate(self, data):
        """
        Implements Cross-Field Validation for Registration Types (Section 3.4.2.1).
        - Local Auth: Requires Phone, Email, and Password.
        - Social Auth: Requires Social ID and Provider.
        """
        auth_provider = data.get('auth_provider', 'local')

        if auth_provider == 'local':
            # Rule: Local users must have a login identity (Phone) and a password
            if not data.get('phone_number'):
                raise serializers.ValidationError({"phone_number": "Phone number is required for local registration."})
            if not data.get('password'):
                raise serializers.ValidationError({"password": "Password is required for local registration."})
        
        elif auth_provider in ['google', 'facebook']:
            # Rule: Social users must have a unique social identifier
            if not data.get('social_id'):
                raise serializers.ValidationError({"social_id": "Social ID is required for social authentication."})
            # Passwords are not required for social users
        
        return data

    @transaction.atomic
    def create(self, validated_data):
        """
        Implementation Logic: Progressive KYC (FR-1.1).
        All accounts are created at Trust Level 1 by default.
        """
        password = validated_data.pop('password', None)
        
        # User instance creation
        user = User.objects.create(**validated_data)

        # Secure password hashing for local users
        if password:
            user.set_password(password)
            user.save()
            
        return user

class FaydaVerificationSerializer(serializers.Serializer):
    """
    Serializer for UC-01: Upgrade to Trust Level 2.
    Links the platform account to the National ID (Fayda) API.
    """
    fayda_id = serializers.CharField(required=True)
    full_name = serializers.CharField(required=True)

    def validate_fayda_id(self, value):
        # Section 5.1.2-A: Basic format validation before API handshake
        if not value.startswith('ET-'):
            raise serializers.ValidationError("Fayda ID must follow the 'ET-XXXX' format.")
        return value
class NGOStaffSerializer(serializers.ModelSerializer):
    """
    NGO_STAFF Serializer - Section 3.4.2.3 & UC-02
    Implements institutional accountability and multi-tenant linkage.
    """
    
    # --- Read-Only Fields ---
    staff_id = serializers.ReadOnlyField()
    uuid = serializers.ReadOnlyField()
    
    # To display human-readable info in the API response
    user_full_name = serializers.ReadOnlyField(source='user.full_name')
    ngo_name = serializers.ReadOnlyField(source='ngo.ngo_name')

    class Meta:
        model = NGOStaff
        fields = [
            'staff_id', 'uuid', 'ngo', 'ngo_name', 'user', 'user_full_name',
            'staff_role', 'can_approve', 'onboarded_by', 'is_active'
        ]

    # --- Validations (Logic from Section 3.4.2.3) ---

    def validate(self, data):
        """
        Ensures organizational integrity and prevents illegal self-onboarding.
        """
        target_user = data.get('user')
        onboarded_by_admin = data.get('onboarded_by')
        target_ngo = data.get('ngo')

        # Rule: Self-onboarding check
        if target_user == onboarded_by_admin:
            raise serializers.ValidationError({
                "onboarded_by": "Conflict of Interest: An admin cannot onboard themselves as a staff member."
            })

        # Rule: Multi-Tenant Stewardship Check
        # The Admin who creates this staff must belong to the target NGO
        if onboarded_by_admin and onboarded_by_admin.ngo != target_ngo:
            raise serializers.ValidationError({
                "onboarded_by": "Authorization Error: You can only onboard staff for your own NGO."
            })

        return data

    @transaction.atomic
    def create(self, validated_data):
        """
        Custom create to enforce FR-1.3 & FR-1.5:
        When a staff record is created, the User instance must be updated 
        to reflect their NGO affiliation and staff status.
        """
        # Create the staff linking record
        staff_profile = NGOStaff.objects.create(**validated_data)
        
        # Syncing the User Identity (Multi-Tenant Isolation)
        # Section 3.4.2.1: Link the unified account to the institution
        user = staff_profile.user
        user.ngo = staff_profile.ngo
        user.is_staff = True  # Grants access to the NGO Dashboard
        user.mfa_enabled = True # Mandatory for NGO accounts (NFR-2.4.1.2)
        user.save()
        
        return staff_profile

    def update(self, instance, validated_data):
        """
        Handles Role or Permission changes (e.g., revoking can_approve).
        """
        # If staff is deactivated, we should consider if they still have is_staff access
        is_active = validated_data.get('is_active', instance.is_active)
        if not is_active:
            user = instance.user
            user.is_staff = False
            user.save()
            
        return super().update(instance, validated_data)