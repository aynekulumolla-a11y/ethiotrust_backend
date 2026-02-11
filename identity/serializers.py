from rest_framework import serializers
from django.utils import timezone
from .models import NGO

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

    class Meta:
        model = NGO
        fields = [
            'ngo_id', 'uuid', 'ngo_name', 'license_number', 
            'acso_certificate', 'bank_account_chapa', 'is_locked', 
            'office_address', 'admin_user', 'onboarded_by', 'activated_at'
        ]

    # --- Field Level Validations ---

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
        validated_data['activated_at'] = timezone.now()
        return super().create(validated_data)