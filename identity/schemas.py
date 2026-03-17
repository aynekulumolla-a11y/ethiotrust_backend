from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiExample
from .serializers import UserSerializer, FaydaVerificationSerializer, UserBlacklistSerializer

# --- 1. Registration & Verification Schemas ---

REGISTER_SCHEMA = extend_schema(
    summary="User Registration (L1)",
    description=(
        "Initiates the registration process. The system creates a 'Pending' account "
        "and dispatches a 6-digit verification code to the user's email address. "
        "No authentication tokens are issued at this stage."
    ),
    request=UserSerializer, 
    responses={
        201: {
            "type": "object",
            "properties": {
                "status": {"type": "string", "example": "pending_verification"},
                "message": {"type": "string", "example": "Please enter the 6-digit code sent to your email."},
                "user": {
                    "type": "object",
                    "properties": {
                        "user_id": {"type": "string", "format": "uuid"},
                        "email": {"type": "string"},
                        "phone_number": {"type": "string"}
                    }
                },
                "next_step": {"type": "string", "example": "/api/v1/auth/verify-email/"}
            }
        },
        400: { "description": "Validation Error - Invalid data provided." }
    },
    tags=['Authentication']
)

VERIFY_EMAIL_SCHEMA = extend_schema(
    summary="Email OTP Verification",
    description=(
        "Validates the 6-digit OTP sent via email. Upon successful verification, "
        "the account is activated and JWT authentication tokens are issued."
    ),
    request={
        "type": "object",
        "properties": {
            "email": {"type": "string", "format": "email", "example": "user@example.com"},
            "otp": {"type": "string", "maxLength": 6, "example": "123456"}
        },
        "required": ["email", "otp"]
    },
    responses={
        200: {
            "type": "object",
            "properties": {
                "status": {"type": "string", "example": "success"},
                "message": {"type": "string", "example": "Email verified successfully."},
                "tokens": {
                    "type": "object",
                    "properties": {
                        "refresh": {"type": "string"},
                        "access": {"type": "string"}
                    }
                }
            }
        },
        400: {"description": "Invalid or expired verification code."},
        403: {"description": "Account is banned and cannot be activated."}
    },
    tags=['Authentication']
)
RESEND_OTP_SCHEMA = extend_schema(
    summary="Resend Email OTP",
    description=(
        "Allows users to request a new 6-digit verification code if the previous one "
        "was not received or has expired. Requires a valid, registered email address."
    ),
    request={
        "application/json": {
            "type": "object",
            "properties": {
                "email": {"type": "string", "format": "email", "example": "user@example.com"}
            },
            "required": ["email"]
        }
    },
    responses={
        200: OpenApiExample(
            "Success Response",
            value={"status": "success", "message": "A new verification code has been sent to your email."}
        ),
        400: OpenApiExample(
            "Error Response",
            value={"error": "Email field is required or account is already active."}
        ),
        404: OpenApiExample(
            "Not Found",
            value={"error": "User with this email not found."}
        ),
        403: OpenApiExample(
            "Banned",
            value={"error": "Cannot send OTP to a banned account."}
        )
    },
    tags=["Authentication"]
)

SOCIAL_AUTH_SCHEMA = extend_schema(
    summary="Social Media Authentication",
    description=(
        "Handles OAuth2 authentication via third-party providers (Google or Facebook). "
        "Expects a provider identifier and a valid ID Token from the provider's SDK."
    ),
    request={
        "type": "object",
        "properties": {
            "provider": {"type": "string", "enum": ["google", "facebook"]},
            "token": {"type": "string", "description": "ID Token obtained from the Google/Facebook SDK."}
        },
        "required": ["provider", "token"]
    },
    responses={
        200: {
            "type": "object", 
            "properties": {
                "message": {"type": "string", "example": "Login successful"},
                "user": {"type": "object"},
                "tokens": {
                    "type": "object",
                    "properties": {
                        "refresh": {"type": "string"},
                        "access": {"type": "string"}
                    }
                }
            }
        },
        400: {"description": "Invalid provider or token."},
        403: {"description": "Account is restricted or banned."}
    },
    tags=['Authentication']
)

# --- 2. Login & MFA Schemas ---

LOGIN_SCHEMA = extend_schema(
    summary="User Login",
    description=(
        "Authenticates users via Email and Password. If MFA is enabled, the response "
        "will include `mfa_required: true` and a `mfa_type`, necessitating a follow-up "
        "call to the verify-mfa endpoint."
    ),
    request={
        "type": "object",
        "properties": {
            "email": {"type": "string", "format": "email"},
            "password": {"type": "string"}
        },
        "required": ["email", "password"]
    },
    responses={
        200: {
            "type": "object",
            "description": "Dual-response: Either issues full JWT tokens or requests MFA verification.",
            "examples": {
                "Direct Login": {
                    "value": {
                        "user": {"full_name": "John Doe"},
                        "tokens": {"refresh": "...", "access": "..."}
                    }
                },
                "MFA Required": {
                    "value": {
                        "mfa_required": True, 
                        "mfa_type": "EMAIL", 
                        "message": "Please enter your two-factor authentication code."
                    }
                }
            }
        },
        401: {"description": "Invalid credentials."},
        403: {"description": "Account is banned or restricted."}
    },
    tags=['Authentication']
)

VERIFY_MFA_SCHEMA = extend_schema(
    summary="MFA OTP Verification",
    description=(
        "Validates the second-factor authentication code (OTP) for users with MFA enabled. "
        "Upon successful validation, final JWT access and refresh tokens are issued."
    ),
    request={
        "type": "object",
        "properties": {
            "email": {"type": "string", "format": "email", "example": "user@example.com"},
            "code": {"type": "string", "maxLength": 6, "example": "123456"}
        },
        "required": ["email", "code"]
    },
    responses={
        200: {
            "type": "object",
            "properties": {
                "user": {"type": "object"},
                "tokens": {"type": "object"}
            }
        },
        400: {"description": "Invalid or expired MFA code."},
        403: {"description": "Access denied due to account restrictions."}
    },
    tags=['Authentication']
)

# --- 3. Profile & Identity ---
MANAGE_PROFILE_SCHEMA = extend_schema(
    summary="User Profile Management (GET/PATCH)",
    description="Retrieves the current authenticated user's profile or partially updates profile details.",
    request=UserSerializer,
    responses={200: UserSerializer},
    tags=['Identity & Profile']
)

UPGRADE_FAYDA_SCHEMA = extend_schema(
    summary="Fayda Identity Verification (L2 Upgrade)",
    description="Authenticates the user's identity using the National Fayda ID system to increase trust level.",
    request=FaydaVerificationSerializer,
    responses={200: {
        "type": "object", 
        "properties": {
            "status": {"type": "string", "example": "success"}, 
            "trust_level": {"type": "string", "example": "LEVEL_2"},
            "message": {"type": "string"}
        }
    }},
    tags=['Identity & Profile']
)

# --- 4. Security & Password ---
FORGOT_PASSWORD_SCHEMA = extend_schema(
    summary="Password Recovery Initiation",
    description="Sends a password reset OTP to the user's registered email address.",
    tags=['Security & Password']
)

RESET_PASSWORD_SCHEMA = extend_schema(
    summary="Reset Password with OTP",
    description="Resets the user's password using the recovery OTP received via email.",
    tags=['Security & Password']
)

CHANGE_PASSWORD_SCHEMA = extend_schema(
    summary="Change Account Password",
    description="Updates the password for an authenticated user after verifying the old password.",
    tags=['Security & Password']
)

# --- 5. MFA Management & Logout ---
TOGGLE_MFA_SCHEMA = extend_schema(
    summary="Enable/Disable Multi-Factor Authentication",
    description="Allows users to toggle MFA on or off and switch between EMAIL and TOTP methods.",
    tags=['Security & MFA']
)

CONFIRM_MFA_SETUP_SCHEMA = extend_schema(
    summary="Confirm MFA Setup",
    description="Validates and finalizes the MFA configuration (especially for TOTP/App-based MFA).",
    tags=['Security & MFA']
)

LOGOUT_SCHEMA = extend_schema(
    summary="User Logout",
    description="Invalidates the current session by blacklisting the provided Refresh Token.",
    tags=['Authentication']
)

# --- 6. Admin & NGO Management Schemas ---
ADMIN_NGO_VIEWSET_SCHEMAS = {
    "list": extend_schema(summary="List All NGOs", tags=['Admin - NGO Management']),
    "retrieve": extend_schema(summary="Retrieve NGO Details", tags=['Admin - NGO Management']),
    "create": extend_schema(summary="Onboard New NGO", tags=['Admin - NGO Management']),
    "update": extend_schema(summary="Update NGO Profile", tags=['Admin - NGO Management']),
    "partial_update": extend_schema(summary="Partially Update NGO Profile", tags=['Admin - NGO Management']),
    "destroy": extend_schema(summary="Remove NGO from System", tags=['Admin - NGO Management']),
}

FORCE_COMPLIANCE_SCHEMA = extend_schema(
    summary="System-wide Compliance Audit",
    description="UC-06: Automatically identifies and restricts NGOs that have failed to provide required compliance reports.",
    responses={200: {"type": "object", "properties": {"locked_ngos_count": {"type": "integer"}}}},
    tags=['Admin - System Operations']
)

TOGGLE_NGO_LOCK_SCHEMA = extend_schema(
    summary="Manual NGO Status Override (Lock/Unlock)",
    description="Enables system admins to manually lock or unlock an NGO based on compliance fulfillment.",
    responses={200: {"type": "object", "properties": {"is_locked": {"type": "boolean"}}}},
    tags=['Admin - NGO Management']
)

NGO_AUDIT_TRAIL_SCHEMA = extend_schema(
    summary="NGO Governance Audit Trail",
    description="Retrieves the historical record of administrative actions taken on an NGO profile.",
    tags=['Admin - NGO Management']
)

# --- 7. NGO Staff Management Schemas ---
NGO_STAFF_VIEWSET_SCHEMAS = {
    "list": extend_schema(summary="List NGO Staff Members", tags=['NGO Admin - Staffing']),
    "retrieve": extend_schema(summary="Retrieve Staff Details", tags=['NGO Admin - Staffing']),
    "create": extend_schema(summary="Hire New Staff Member", tags=['NGO Admin - Staffing']),
    "update": extend_schema(summary="Update Staff Information", tags=['NGO Admin - Staffing']),
    "destroy": extend_schema(summary="Demote/Remove Staff Member", tags=['NGO Admin - Staffing']),
}

GRANT_ACCESS_SCHEMA = extend_schema(
    summary="Grant Operational Permissions",
    description="Assigns specific privileges like campaign approval or financial reporting to a staff member.",
    tags=['NGO Admin - Governance']
)

BLACKLIST_USER_SCHEMA = extend_schema(
    summary="Local User Blacklisting",
    description="Restricts a specific user from interacting with the organization's local services.",
    tags=['NGO Admin - Reputation']
)

PARDON_USER_SCHEMA = extend_schema(
    summary="Pardon Restricted User",
    description="Removes a user from the local NGO blacklist by administrative decision.",
    tags=['NGO Admin - Reputation']
)

MANAGE_NGO_SCHEMA = extend_schema(
    summary="Manage Institutional Profile",
    description="Allows NGO admins to view and update their own organization's profile details.",
    tags=['NGO Admin - Organization']
)

# ==========================================
# REPUTATION & FRAUD CONTROL SCHEMAS
# ==========================================

REPUTATION_VIEWSET_SCHEMAS = {
    "report_and_blacklist": extend_schema(
        summary="Report Fraudulent User",
        description=(
            "Allows an NGO staff member to report a user for fraudulent activity. "
            "If a user is reported by 3 different organizations, the system triggers "
            "an automatic system-wide (Global Ban) to protect the entire ecosystem."
        ),
        request=UserBlacklistSerializer,
        responses={
            201: {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "example": "success"},
                    "message": {"type": "string", "example": "User has been reported and added to the local blacklist."},
                    "current_report_count": {"type": "integer", "example": 3},
                    "is_globally_banned": {"type": "boolean", "example": True}
                }
            },
            400: {"description": "Invalid data or user already reported by this organization."},
            404: {"description": "Target user not found."}
        },
        tags=['Reputation & Fraud Control']
    ),
    "list_ngo_blacklist": extend_schema(
        summary="View Organization Blacklist",
        description=(
            "Retrieves a list of users specifically restricted by the current NGO. "
            "Includes details on the reason for reporting and the reporting reviewer."
        ),
        responses={
            200: {
                "type": "array", 
                "items": {
                    "type": "object",
                    "properties": {
                        "user_name": {"type": "string"},
                        "phone": {"type": "string"},
                        "reason": {"type": "string"},
                        "reported_by": {"type": "string"},
                        "created_at": {"type": "string", "format": "date-time"}
                    }
                }
            }
        },
        tags=['Reputation & Fraud Control']
    )
}