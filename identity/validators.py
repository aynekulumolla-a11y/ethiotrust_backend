import re
from django.utils.translation import gettext_lazy as _
from core import constants as C
# Importing your custom exceptions
from core.exceptions import (
    IdentityError, 
    ComplianceError, 
    EthioTrustException
)

def validate_international_phone(value):
    """
    Validates international phone numbers based on ITU-T standards.
    Uses ComplianceError for length or format violations.
    """
    pattern = r'^\+\d{7,15}$'
    if not re.match(pattern, value):
        raise ComplianceError(
            detail="Please enter a valid international phone number (e.g., +251..., +1...).",
            code="invalid_phone_format"
        )
    
    if len(value) > C.FIELD_LIMITS['PHONE']:
        raise ComplianceError(
            detail=f"Phone number cannot exceed {C.FIELD_LIMITS['PHONE']} characters.",
            code="phone_length_exceeded"
        )

def validate_chapa_bank_account(value):
    """
    Ensures bank account is numeric and meets Ethiopian standards.
    Uses ComplianceError to flag processing risks.
    """
    if not str(value).isdigit():
        raise ComplianceError(
            detail="Bank account number must contain only digits.",
            code="invalid_bank_account_chars"
        )
    
    if len(str(value)) < 10:
        raise ComplianceError(
            detail="Bank account number is too short for split processing.",
            code="bank_account_too_short"
        )

def validate_fayda_id_format(value):
    """
    Validates the 12-digit Fayda FIN.
    Directly uses IdentityError (403) as per your core exceptions.
    """
    if not re.fullmatch(r'\d{12}', value):
        raise IdentityError(
            detail="Invalid Fayda FIN. Please provide the 12-digit number from your card.",
            code="invalid_fin_format"
        )
    return value

def validate_password_strength(value):
    """
    Enforces system-wide security policy for passwords.
    """
    if len(value) < 8:
        raise ComplianceError(detail="Password must be at least 8 characters.", code="password_too_short")
    if not re.findall(r'[A-Z]', value):
        raise ComplianceError(detail="Password must contain an uppercase letter.", code="password_no_uppercase")
    if not re.findall(r'[0-9]', value):
        raise ComplianceError(detail="Password must contain at least one digit.", code="password_no_digit")
    if not re.findall(r'[!@#$%^&*(),.?":{}|<>]', value):
        raise ComplianceError(detail="Password must contain a special character.", code="password_no_special_char")

def validate_ngo_name_rules(value):
    """
    Validates NGO naming against institutional limits.
    """
    if len(str(value)) < 3:
        raise ComplianceError(detail="NGO name is too short.", code="ngo_name_too_short")
    
    if len(str(value)) > C.FIELD_LIMITS['NAME']:
        raise ComplianceError(
            detail=f"NGO name cannot exceed {C.FIELD_LIMITS['NAME']} characters.",
            code="ngo_name_too_long"
        )