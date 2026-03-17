import os
from django.utils import timezone
from core import constants as C
from core.exceptions import ComplianceError, EthioTrustException
from rest_framework import status

def validate_campaign_goal(value):
    """
    Ensures the campaign fundraising target is a positive non-zero amount.
    """
    if value <= 0:
        raise ComplianceError(
            detail="Campaign goal amount must be greater than 0 ETB.",
            code="INVALID_GOAL_AMOUNT"
        )

def validate_campaign_end_date(value):
    """
    Ensures the campaign end date is set in the future.
    """
    if value <= timezone.now():
        raise ComplianceError(
            detail="The campaign end date must be a future date.",
            code="INVALID_END_DATE"
        )

def validate_file_security(file_obj):
    """
    Secures the system by validating file extensions and sizes 
    against global storage constraints.
    """
    # 1. Extension Validation
    ext = os.path.splitext(file_obj.name)[1][1:].lower()
    if ext not in C.STORAGE['ALLOWED_EXTENSIONS']:
        allowed = ", ".join(C.STORAGE['ALLOWED_EXTENSIONS'])
        raise EthioTrustException(
            detail=f"Unsupported file format. Allowed types are: {allowed}",
            code=C.ERROR_CODES['VALIDATION_ERROR'],
            status_code=status.HTTP_400_BAD_REQUEST
        )

    # 2. File Size Validation
    limit_mb = C.STORAGE['MAX_SIZE_MB']
    if file_obj.size > limit_mb * 1024 * 1024:
        raise EthioTrustException(
            detail=f"File size exceeds the {limit_mb}MB limit.",
            code="FILE_TOO_LARGE",
            status_code=status.HTTP_400_BAD_REQUEST
        )

def validate_ngo_status(ngo_obj):
    """
    Enforces compliance by preventing locked NGOs from initiating new campaigns.
    """
    if hasattr(ngo_obj, 'is_locked') and ngo_obj.is_locked:
        raise ComplianceError(
            detail="This NGO is currently locked due to compliance issues and cannot initiate new campaigns.",
            code=C.ERROR_CODES['FORBIDDEN_LOCKED']
        )

def validate_report_reason(value):
    """
    Ensures community feedback (reports) contain sufficient detail for review.
    """
    if not value or len(value.strip()) < 10:
        raise EthioTrustException(
            detail="Please provide a detailed report reason (minimum 10 characters).",
            code="REPORT_TOO_SHORT",
            status_code=status.HTTP_400_BAD_REQUEST
        )