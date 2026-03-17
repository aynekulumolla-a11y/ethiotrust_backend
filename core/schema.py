from drf_spectacular.utils import extend_schema, OpenApiResponse, OpenApiExample  # <-- OpenApiExample ጨምር
from drf_spectacular.types import OpenApiTypes

dashboard_summary_schema = extend_schema(
    summary="ማዕከላዊ የዳሽቦርድ መረጃ (Unified Dashboard)",
    description="እንደ ተጠቃሚው ስልጣን (Role) የተለያየ መረጃ ይመልሳል",
    responses={
        200: OpenApiResponse(
            description="የተሳካ ጥሪ",
            response=OpenApiTypes.OBJECT,
        ),
    },
    examples=[
        OpenApiExample(
            "Super Admin Example",
            value={
                "overview": {
                    "platform_health": {"total_users": 100, "active_ngos": 5},
                    "financials": {"total_donations_etb": 50000},
                    "risk_center": {"open_alerts_high": 2}
                },
                "identity_deep_dive": {"verified_users": 80, "mfa_adoption_rate": 75.5},
                "campaign_deep_dive": {"live_campaigns": 12},
                "user_role": "SUPER_ADMIN"
            },
            response_only=True,  # ይህ ለሪስፖንስ ብቻ መሆኑን ይገልጻል
        )
    ],
    tags=["Dashboard"]
)