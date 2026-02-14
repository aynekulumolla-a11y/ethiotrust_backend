import re
from django.core.exceptions import ValidationError
from core.exceptions import IdentityError
from django.utils.translation import gettext_lazy as _
from core import constants as C

def validate_ethiopian_phone(value):
    """
    Validates Ethiopian phone format (+251...) and length against FIELD_LIMITS.
    """
    # Regex for +251 followed by 9 digits starting with 1-9
    pattern = r'^\+251[1-9]\d{8}$'
    if not re.match(pattern, value):
        raise ValidationError(
            _("Phone number must start with +251 (e.g., +251911223344)")
        )
    
    # Check against global constant limit
    if len(value) > C.FIELD_LIMITS['PHONE']:
        raise ValidationError(
            _(f"Phone number cannot exceed {C.FIELD_LIMITS['PHONE']} characters.")
        )

def validate_chapa_bank_account(value):
    """
    Ensures bank account is numeric and sufficient for Chapa 95/5 split processing.
    """
    if not str(value).isdigit():
        raise ValidationError(_("Bank account number must contain only digits."))
    
    # Standard Ethiopian bank account length check (Min 10)
    if len(str(value)) < 10:
        raise ValidationError(_("Bank account number is too short."))

def validate_fayda_id_format(value):
    """
    Validates the 12-digit FIN (Fayda Identification Number) from the back of the card.
    """
    # 12 አሃዝ መሆኑን እና ቁጥር ብቻ መሆኑን መፈተሽ
    if not re.fullmatch(r'\d{12}', value):
        raise IdentityError(
            detail="ትክክለኛ ያልሆነ የፋይዳ ቁጥር። እባክዎ በካርዱ ጀርባ ያለውን 12 አሃዝ ቁጥር ያስገቡ።",
            code="invalid_fin_format"
        )
    return value

def validate_password_strength(value):
    """
    Enforces strong password policy (Chapter 5: Security & Compliance).
    """
    if len(value) < 8:
        raise ValidationError(_("Password must be at least 8 characters long."))
    if not re.findall(r'[A-Z]', value):
        raise ValidationError(_("Password must contain at least one uppercase letter (A-Z)."))
    if not re.findall(r'[0-9]', value):
        raise ValidationError(_("Password must contain at least one digit (0-9)."))
    if not re.findall(r'[!@#$%^&*(),.?":{}|<>]', value):
        raise ValidationError(_("Password must contain at least one special character (!@#$...)."))

def validate_ngo_name_rules(value):
    """
    Validates NGO institutional name length based on FIELD_LIMITS.
    """
    if len(str(value)) < 3:
        raise ValidationError(_("NGO name is too short."))
    if len(str(value)) > C.FIELD_LIMITS['NAME']:
        raise ValidationError(
            _(f"NGO name cannot exceed {C.FIELD_LIMITS['NAME']} characters.")
        )