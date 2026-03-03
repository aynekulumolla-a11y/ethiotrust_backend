from drf_spectacular.utils import extend_schema,extend_schema_view,OpenApiParameter, OpenApiExample
from .serializers import UserSerializer, FaydaVerificationSerializer
from .serializers import UserBlacklistSerializer

# --- 1. Registration & Verification ---
REGISTER_SCHEMA = extend_schema(
    summary="አዲስ ተጠቃሚ መመዝገቢያ (Registration)",
    description="ተጠቃሚው መረጃውን ይልካል፣ ሲስተሙ አካውንቱን 'Pending' አድርጎ የኢሜል ማረጋገጫ ኮድ ይልካል።",
    request=UserSerializer, 
    responses={
        201: {
            "type": "object",
            "properties": {
                "status": {"type": "string", "example": "pending_verification"},
                "message": {"type": "string", "example": "እባክዎ ወደ ኢሜልዎ የተላከውን ባለ 6 አሃዝ ኮድ ያስገቡ።"},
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
        400: { "description": "የመረጃ ስህተት (Validation Error)" }
    },
    tags=['Authentication']
)

VERIFY_EMAIL_SCHEMA = extend_schema(
    summary="የኢሜል OTP ማረጋገጫ",
    description="በኢሜል የተላከውን ባለ 6 አሃዝ ኮድ በማረጋገጥ አካውንቱን ያነቃቃል።",
    request={
        "type": "object",
        "properties": {
            "email": {"type": "string", "format": "email", "example": "user@example.com"},
            "otp": {"type": "string", "maxLength": 6, "example": "123456"}
        },
        "required": ["email", "otp"] # <--- ይህ መስመር ነው Warning-ኡን የሚያጠፋው
    },
    responses={
        200: {
            "type": "object",
            "properties": {
                "status": {"type": "string", "example": "success"},
                "message": {"type": "string"},
                "tokens": {
                    "type": "object",
                    "properties": {
                        "refresh": {"type": "string"},
                        "access": {"type": "string"}
                    }
                }
            }
        },
        400: {"description": "የተሳሳተ ወይም ጊዜው ያለፈበት ኮድ።"}
    },
    tags=['Authentication']
)
RESEND_OTP_SCHEMA = extend_schema(
    summary="Resend Email OTP",
    description="ተጠቃሚው ኮድ ካልደረሰው በኢሜሉ አማካኝነት አዲስ ኮድ እንዲላክለት ይጠይቃል።",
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
            value={"status": "success", "message": "አዲስ የማረጋገጫ ኮድ ወደ ኢሜልዎ ተልኳል።"}
        ),
        400: OpenApiExample(
            "Error Response",
            value={"error": "ኢሜል ማስገባት ግዴታ ነው።"}
        ),
        404: OpenApiExample(
            "Not Found",
            value={"error": "ተጠቃሚው አልተገኘም።"}
        )
    },
    tags=["Authentication"]
)
SOCIAL_AUTH_SCHEMA = extend_schema(
    summary="የሶሻል ሚዲያ መግቢያ (Social Auth)",
    description="በ Google ወይም በ Facebook በኩል ለመግባት ያገለግላል።",
    request={
        "type": "object",
        "properties": {
            "provider": {"type": "string", "enum": ["google", "facebook"]},
            "token": {"type": "string", "description": "ከ Google/Facebook የተገኘ ID Token"}
        },
        "required": ["provider", "token"]
    },
    responses={200: {"type": "object", "properties": {"tokens": {"type": "object"}}}},
    tags=['Authentication']
)

# --- 2. Login & MFA ---
LOGIN_SCHEMA = extend_schema(
    summary="የተጠቃሚ መግቢያ (Login)",
    description="ተጠቃሚው በኢሜል እና በፓስወርድ ይገባል። MFA ካለው `mfa_required: true` ይመልሳል።",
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
            "description": "ሁለት አይነት ውጤት (Direct Login ወይም MFA Required)",
            "examples": {
                "MFA Required": {"value": {"mfa_required": True, "mfa_type": "EMAIL"}}
            }
        }
    },
    tags=['Authentication']
)

VERIFY_MFA_SCHEMA = extend_schema(
    summary="የባለሁለት ደረጃ ማረጋገጫ (MFA Verification)",
    description="MFA ለነቃባቸው ተጠቃሚዎች ኮድ በማረጋገጥ የ JWT Tokens ይሰጣል።",
    request={
        "type": "object",
        "properties": {
            "email": {"type": "string", "format": "email", "example": "user@example.com"},
            "code": {"type": "string", "maxLength": 6, "example": "123456"}
        },
        "required": ["email", "code"] # <--- ይህ መስመር ነው Warning-ኡን የሚያጠፋው
    },
    tags=['Authentication']
)

# --- 3. Profile & Identity ---
MANAGE_PROFILE_SCHEMA = extend_schema(
    summary="የራሴ ፕሮፋይል መረጃ (GET/PATCH)",
    request=UserSerializer,
    responses={200: UserSerializer},
    tags=['Identity & Profile']
)

UPGRADE_FAYDA_SCHEMA = extend_schema(
    summary="በፋይዳ (Fayda ID) ማንነትን ማረጋገጫ",
    request=FaydaVerificationSerializer,
    responses={200: {"type": "object", "properties": {"status": {"type": "string"}, "trust_level": {"type": "string"}}}},
    tags=['Identity & Profile']
)

# --- 4. Security & Password ---
FORGOT_PASSWORD_SCHEMA = extend_schema(summary="የይለፍ ቃል መርሻ", tags=['Security & Password'])
RESET_PASSWORD_SCHEMA = extend_schema(summary="የይለፍ ቃል መቀየሪያ", tags=['Security & Password'])
CHANGE_PASSWORD_SCHEMA = extend_schema(summary="የይለፍ ቃል ማደሻ", tags=['Security & Password'])

# --- 5. MFA Management & Logout ---
TOGGLE_MFA_SCHEMA = extend_schema(summary="MFA ማብሪያ/ማጥፊያ", tags=['Security & MFA'])
CONFIRM_MFA_SETUP_SCHEMA = extend_schema(summary="የ MFA ዝግጅት ማረጋገጫ", tags=['Security & MFA'])
LOGOUT_SCHEMA = extend_schema(summary="ከሲስተሙ መውጫ (Logout)", tags=['Authentication'])
ADMIN_NGO_VIEWSET_SCHEMAS = {
    "list": extend_schema(summary="የሁሉም NGOዎች ዝርዝር", tags=['Admin - NGO Management']),
    "retrieve": extend_schema(summary="የአንድ NGO ዝርዝር መረጃ", tags=['Admin - NGO Management']),
    "create": extend_schema(summary="አዲስ NGO መመዝገቢያ (Onboarding)", tags=['Admin - NGO Management']),
    "update": extend_schema(summary="የNGO መረጃ ማደሻ", tags=['Admin - NGO Management']),
    "partial_update": extend_schema(summary="የNGO መረጃ በከፊል ማደሻ", tags=['Admin - NGO Management']),
    "destroy": extend_schema(summary="NGOን ከሲስተሙ መሰረዣ", tags=['Admin - NGO Management']),
}

FORCE_COMPLIANCE_SCHEMA = extend_schema(
    summary="የሲስተም የህግ ማስከበር ፍተሻ (Compliance Check)",
    description="UC-06: ሪፖርት ያላቀረቡ NGOዎችን በራስ-ሰር ፈልጎ ያግዳል።",
    responses={200: {"type": "object", "properties": {"locked_ngos_count": {"type": "integer"}}}},
    tags=['Admin - System Operations']
)

TOGGLE_NGO_LOCK_SCHEMA = extend_schema(
    summary="NGOን መቆለፊያ/መፍቻ (Lock Toggle)",
    description="አንድን NGO በእጅ ለመቆለፍ ወይም ለመፍታት (Manual Override)።",
    responses={200: {"type": "object", "properties": {"is_locked": {"type": "boolean"}}}},
    tags=['Admin - NGO Management']
)

NGO_AUDIT_TRAIL_SCHEMA = extend_schema(
    summary="የNGO ታሪክና ኦዲት (Audit Trail)",
    tags=['Admin - NGO Management']
    
)
# ==========================================
# NGO STAFF MANAGEMENT SCHEMAS
# ==========================================

NGO_STAFF_VIEWSET_SCHEMAS = {
    "list": extend_schema(summary="የድርጅቱ ሰራተኞች ዝርዝር", tags=['NGO Admin - Staffing']),
    "retrieve": extend_schema(summary="የአንድ ሰራተኛ ዝርዝር መረጃ", tags=['NGO Admin - Staffing']),
    "create": extend_schema(summary="አዲስ ሰራተኛ መቅጠር (Add Staff)", tags=['NGO Admin - Staffing']),
    "update": extend_schema(summary="የሰራተኛ መረጃ ማደሻ", tags=['NGO Admin - Staffing']),
    "destroy": extend_schema(summary="ሰራተኛን ከስልጣን ማውረድ (Demote)", tags=['NGO Admin - Staffing']),
}

GRANT_ACCESS_SCHEMA = extend_schema(
    summary="ለሰራተኛ ስልጣን መስጠት (Grant Permissions)",
    description="ካምፔይን የማጽደቅ ወይም የገንዘብ እንቅስቃሴ የማየት ስልጣን መስጫ።",
    tags=['NGO Admin - Governance']
)

BLACKLIST_USER_SCHEMA = extend_schema(
    summary="ተጠቃሚን በጥቁር መዝገብ ውስጥ መክተት (Local Blacklist)",
    description="አንድን ተጠቃሚ ድርጅቱ እንዳያስተናግደው ማገጃ።",
    tags=['NGO Admin - Reputation']
)

PARDON_USER_SCHEMA = extend_schema(
    summary="ለታገደ ተጠቃሚ ይቅርታ ማድረግ (Pardon)",
    tags=['NGO Admin - Reputation']
)

MANAGE_NGO_SCHEMA = extend_schema(
    summary="የድርጅቱ መረጃ (My NGO)",
    tags=['NGO Admin - Organization']
)

# ==========================================
# REPUTATION & FRAUD CONTROL SCHEMAS
# ==========================================

REPORT_FRAUD_SCHEMA = extend_schema(
    summary="አጭበርባሪ ተጠቃሚን ሪፖርት ማድረጊያ",
    description="3 ድርጅቶች ሪፖርት ካደረጉት በሲስተም ደረጃ (Global Ban) ይታገዳል።",
    tags=['Reputation & Fraud Control']
)

MY_BLACKLIST_SCHEMA = extend_schema(
    summary="የድርጅቱ ጥቁር መዝገብ ዝርዝር",
    tags=['Reputation & Fraud Control']
)
# ==========================================
# REPUTATION & FRAUD CONTROL SCHEMAS
# ==========================================

REPUTATION_VIEWSET_SCHEMAS = {
    "report_and_blacklist": extend_schema(
        summary="አጭበርባሪ ተጠቃሚን ሪፖርት ማድረጊያ",
        description=(
            "አንድ የNGO ሰራተኛ አጭበርባሪ ነው ብሎ ያመነበትን ሰው ሪፖርት ያደርጋል። "
            "ተጠቃሚው በ 3 የተለያዩ ድርጅቶች ሪፖርት ከተደረገ በሲስተም ደረጃ በራስ-ሰር (Global Ban) ይታገዳል።"
        ),
        request=UserBlacklistSerializer,
        responses={
            201: {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "example": "success"},
                    "message": {"type": "string"},
                    "current_report_count": {"type": "integer", "example": 3},
                    "is_globally_banned": {"type": "boolean", "example": True}
                }
            }
        },
        tags=['Reputation & Fraud Control']
    ),
    "list_ngo_blacklist": extend_schema(
        summary="የድርጅቱ ጥቁር መዝገብ ዝርዝር",
        description="በዚህ ድርጅት ብቻ የታገዱ ተጠቃሚዎችን ዝርዝር ለማየት ያገለግላል።",
        responses={200: {"type": "array", "items": {"type": "object"}}},
        tags=['Reputation & Fraud Control']
    )
}