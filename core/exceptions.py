"""
Core Exceptions for EthioTrust System.

Standardized error structure used across all modules.
Format: { "detail": "Amharic message for user", "code": "Technical error code" }
"""

from rest_framework.exceptions import APIException
from rest_framework import status

class EthioTrustException(APIException):
    """
    Base Exception for EthioTrust.
    Ensures consistent error response format.
    """
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "ያልተጠበቀ ስህተት ተከስቷል። እባክዎ ቆይተው ይሞክሩ።"
    default_code = "system_error"

    def __init__(self, detail=None, code=None, status_code=None):
        if status_code:
            self.status_code = status_code
        super().__init__(detail, code)

# --- Identity & Verification Exceptions (403 Forbidden) ---
class IdentityError(EthioTrustException):
    """KYC, Fayda mismatch, or low trust level errors."""
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "የማንነት ማረጋገጫ አልተሳካም። እባክዎ መረጃዎን በትክክል ያስገቡ።"
    default_code = "identity_verification_failed"

# --- Business Logic & Compliance Exceptions (422 Unprocessable) ---
class ComplianceError(EthioTrustException):
    """NGO Lock, Missing PoD, and Duplicate registration errors."""
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_detail = "የድርጅትዎ መረጃ የሲስተሙን መመሪያ አያሟላም። (ለምሳሌ፡ ሰነድ ያልተሟላ ወይም አካውንቱ የታገደ)።"
    default_code = "compliance_failure"

# --- Permission & Role Exceptions (401/403) ---
class PermissionDeniedError(EthioTrustException):
    """Tenant isolation and Role-based access violations."""
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "ይህንን ተግባር ለማከናወን የሚያስችል ስልጣን የሎትም።"
    default_code = "permission_denied"

# --- External Service Exceptions (503 Service Unavailable) ---
class ServiceUnavailableError(EthioTrustException):
    """Fayda API downtime or Circuit Breaker triggers."""
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "የማንነት ማረጋገጫ አገልግሎት (ፋይዳ) ለጊዜው ስላልተገኘ እባክዎ ቆይተው ይሞክሩ።"
    default_code = "external_service_unavailable"