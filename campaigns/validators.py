import os
from django.utils import timezone
from django.core.exceptions import ValidationError
from core import constants as C
from core.exceptions import ComplianceError, EthioTrustException
from rest_framework import status

def validate_campaign_goal(value):
    """
    የካምፔይን የገንዘብ መጠን ከዜሮ በላይ መሆኑን ያረጋግጣል።
    """
    if value <= 0:
        raise ComplianceError(
            detail="የካምፔይን የገንዘብ ግብ ከ 0 ብር በላይ መሆን አለበት።",
            code="INVALID_GOAL_AMOUNT"
        )

def validate_campaign_end_date(value):
    """
    የካምፔይን ማብቂያ ቀን ከዛሬ በፊት አለመሆኑን ያረጋግጣል።
    """
    if value <= timezone.now():
        raise ComplianceError(
            detail="የካምፔይን ማብቂያ ቀን ከዛሬ በኋላ መሆን አለበት።",
            code="INVALID_END_DATE"
        )

def validate_file_security(file_obj):
    """
    የተጫኑ ፋይሎችን አይነት (Extension) እና መጠን (Size) ከ constants.py አንጻር ያረጋግጣል።
    """
    # 1. የፋይል አይነት ቼክ (Extension)
    ext = os.path.splitext(file_obj.name)[1][1:].lower()
    if ext not in C.STORAGE['ALLOWED_EXTENSIONS']:
        raise EthioTrustException(
            detail=f"ያልተፈቀደ የፋይል አይነት። የተፈቀዱት: {', '.join(C.STORAGE['ALLOWED_EXTENSIONS'])}",
            code=C.ERROR_CODES['VALIDATION_ERROR'],
            status_code=status.HTTP_400_BAD_REQUEST
        )

    # 2. የፋይል መጠን ቼክ (Size)
    limit_mb = C.STORAGE['MAX_SIZE_MB']
    if file_obj.size > limit_mb * 1024 * 1024:
        raise EthioTrustException(
            detail=f"የፋይል መጠን ከ {limit_mb}MB መብለጥ የለበትም።",
            code="FILE_TOO_LARGE",
            status_code=status.HTTP_400_BAD_REQUEST
        )

def validate_ngo_status(ngo_obj):
    """
    NGOው የታገደ (Locked) መሆኑን ያረጋግጣል።
    Locked ከሆነ አዲስ ካምፔይን መክፈት አይችልም።
    """
    # እዚህ ጋር በ NGO ሞዴል ላይ 'is_locked' የሚል ፊልድ ካለህ ቼክ ያደርጋል
    if hasattr(ngo_obj, 'is_locked') and ngo_obj.is_locked:
        raise ComplianceError(
            detail="ይህ NGO በ compliance ምክንያት የታገደ በመሆኑ አዲስ ካምፔይን መጀመር አይችልም።",
            code=C.ERROR_CODES['FORBIDDEN_LOCKED']
        )

def validate_report_reason(value):
    """
    የሪፖርት ምክንያት ባዶ አለመሆኑን እና ዝቅተኛ ርዝመት ይኖረው እንደሆነ ያረጋግጣል።
    """
    if len(value.strip()) < 10:
        raise EthioTrustException(
            detail="እባክዎ ሪፖርት የሚያደርጉበትን ምክንያት በዝርዝር (ቢያንስ 10 ቃላት) ይጻፉ።",
            code="REPORT_TOO_SHORT",
            status_code=status.HTTP_400_BAD_REQUEST
        )