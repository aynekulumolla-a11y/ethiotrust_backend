from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes
from .serializers import AuditLogSerializer, RiskAlertSerializer, TimelineSerializer

# 1. Audit Log Documentation
audit_log_list_docs = extend_schema(
    summary="List System Audit Logs",
    description="Enables Administrators to track all system activities and modifications (e.g., campaign creation, payment processing, etc.) for accountability.",
    responses={200: AuditLogSerializer(many=True)}
)

# 2. Risk Alert Documentation
risk_alert_docs = {
    "list": extend_schema(
        summary="List All Risk Alerts",
        parameters=[
            OpenApiParameter("risk_level", type=OpenApiTypes.STR, description="Filter by risk severity: HIGH, MEDIUM, LOW"),
            OpenApiParameter("resolution_status", type=OpenApiTypes.STR, description="Filter by status: PENDING, RESOLVED, DISMISSED"),
        ]
    ),
    "patch": extend_schema(
        summary="Update Risk Alert Status",
        description="Used to modify the resolution status of a specific risk alert (e.g., marking as RESOLVED).",
        request=RiskAlertSerializer,
        responses={200: RiskAlertSerializer}
    )
}

# 3. Timeline Documentation
timeline_docs = extend_schema(
    summary="Retrieve Campaign Timelines",
    description="Publicly presents the chronological stages of a campaign from initiation to completion to ensure full transparency.",
    parameters=[
        OpenApiParameter(
            name='campaign_id', 
            type=OpenApiTypes.INT, 
            location=OpenApiParameter.QUERY, 
            description='Provide the ID to retrieve the timeline for a specific campaign.',
            required=False
        )
    ],
    responses={200: TimelineSerializer(many=True)}
)