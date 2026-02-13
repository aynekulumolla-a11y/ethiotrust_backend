from rest_framework.exceptions import APIException
from rest_framework import status

class EthioTrustException(APIException):
    """
    Base Exception for EthioTrust.
    Format: { "error_code": "code", "message": "detail" }
    """
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "An unexpected error occurred."
    default_code = "error"

    def __init__(self, detail=None, code=None, status_code=None):
        if status_code:
            self.status_code = status_code
        if detail:
            self.detail = detail
        if code:
            self.code = code
        super().__init__(detail, code)

# --- Identity & Verification Exceptions (403 Forbidden) ---
class IdentityError(EthioTrustException):
    """ለ KYC ደረጃ፣ ለፋይዳ ስም አለመመሳሰል እና ለዝቅተኛ Trust Level የሚሆን"""
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Identity verification failed or required."
    default_code = "identity_verification_failed"

# --- Business Logic & Compliance Exceptions (422 Unprocessable) ---
class ComplianceError(EthioTrustException):
    """ለ NGO መቆለፍ፣ ለ PoD መቅረት እና ለተደራራቢ ምዝገባዎች (Duplicate) የሚሆን"""
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_detail = "Business rule violation or organization non-compliant."
    default_code = "compliance_failure"

# --- Permission & Role Exceptions (401/403) ---
class PermissionDeniedError(EthioTrustException):
    """ለ Tenant Isolation ጥሰት እና ላልተፈቀደ ስልጣን የሚሆን"""
    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "Unauthorized: Access denied due to role or tenant restriction."
    default_code = "permission_denied"

# --- External Service Exceptions (503 Service Unavailable) ---
class ServiceUnavailableError(EthioTrustException):
    """ለ Fayda API መዘጋት ወይም ለ Circuit Breaker የሚሆን"""
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "External identity service is currently unavailable."
    default_code = "service_throttled"