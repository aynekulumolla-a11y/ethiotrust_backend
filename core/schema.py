"""
API Documentation Schemas for EthioTrust Core Module.

Utilizes drf-spectacular to define complex response shapes and 
multi-role dashboard examples for the Swagger UI.
"""

from drf_spectacular.utils import extend_schema, OpenApiResponse, OpenApiExample
from drf_spectacular.types import OpenApiTypes

# -----------------------------------------------------------------------------
# Dashboard Summary Schema
# -----------------------------------------------------------------------------
dashboard_summary_schema = extend_schema(
    summary="Unified Dashboard Summary",
    description=(
        "Returns dynamic statistics based on the authenticated user's role. "
        "Admins see global stats, while NGO staff see organization-specific metrics."
    ),
    responses={
        200: OpenApiResponse(
            description="Successful retrieval of dashboard statistics.",
            response=OpenApiTypes.OBJECT,
        ),
        401: OpenApiResponse(description="Unauthorized: Invalid or missing token."),
    },
    examples=[
        OpenApiExample(
            "Super Admin Dashboard View",
            description="Global overview for system-wide administrators.",
            value={
                "user_role": "SUPER_ADMIN",
                "overview": {
                    "platform_health": {"total_users": 1500, "active_ngos": 25},
                    "financials": {"total_donations_etb": 2500000.00},
                    "risk_center": {"open_alerts_high": 3}
                },
                "identity_metrics": {"verified_users": 1200, "mfa_adoption_rate": 85.0},
                "campaign_metrics": {"live_campaigns": 45, "pending_review": 7}
            },
            response_only=True,
        ),
        OpenApiExample(
            "NGO Admin Dashboard View",
            description="Metrics specific to an NGO's own campaigns and staff.",
            value={
                "user_role": "NGO_ADMIN",
                "organization": "Hope for Ethiopia",
                "my_metrics": {
                    "active_campaigns": 3,
                    "total_raised_etb": 450000.00,
                    "pending_disbursements": 1
                },
                "compliance_status": {"is_locked": False, "pending_pods": 0}
            },
            response_only=True,
        )
    ],
    tags=["Core Analytics"]
)