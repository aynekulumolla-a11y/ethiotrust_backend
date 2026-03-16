"""
Custom User Managers for EthioTrust Identity Module.
Integrated with Core Exceptions for standardized API responses.
"""

from django.contrib.auth.models import BaseUserManager
from core import constants as C
from core.exceptions import ComplianceError, IdentityError

class EthioTrustUserManager(BaseUserManager):
    """
    Custom manager for the EthioTrust Platform.
    Enforces compliance and standardized error handling during user creation.
    """

    def create_user(self, email, password=None, phone_number=None, **extra_fields):
        """
        Creates and saves a regular User.
        Raises ComplianceError if mandatory fields are missing.
        """
        if not email:
            raise ComplianceError(
                detail="ኢሜይል (Email) ለምዝገባ ግዴታ ነው።",
                code="missing_email"
            )
        
        email = self.normalize_email(email).lower()
        
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('trust_level', C.TRUST_LEVELS['BASIC'])

        user = self.model(
            email=email,
            phone_number=phone_number,
            **extra_fields
        )

        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()

        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """
        Creates a System Admin with verified status.
        """
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('trust_level', C.TRUST_LEVELS['VERIFIED'])

        if extra_fields.get('is_staff') is not True:
            raise IdentityError(
                detail="Superuser መሆን የሚችለው 'is_staff' True ሲሆን ብቻ ነው።",
                code="invalid_superuser_staff_status"
            )
            
        if extra_fields.get('is_superuser') is not True:
            raise IdentityError(
                detail="Superuser መሆን የሚችለው 'is_superuser' True ሲሆን ብቻ ነው።",
                code="invalid_superuser_status"
            )

        return self.create_user(email, password, **extra_fields)

    def create_ngo_user(self, email, password, **extra_fields):
        """
        Helper to create NGO members with Staff privileges.
        """
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('trust_level', C.TRUST_LEVELS['VERIFIED'])
        
        return self.create_user(email, password, **extra_fields)