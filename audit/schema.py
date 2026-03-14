from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes
from .serializers import AuditLogSerializer, RiskAlertSerializer, TimelineSerializer

# 1. Audit Log Documentation
audit_log_list_docs = extend_schema(
    summary="የሲስተም ኦዲት መዝገቦችን ዝርዝር ያሳያል",
    description="አድሚኖች በሲስተሙ ውስጥ የተከናወኑ ማንኛቸውም ለውጦችን (ካምፔይን መፍጠር፣ ክፍያ...) እንዲከታተሉ ይረዳል።",
    responses={200: AuditLogSerializer(many=True)}
)

# 2. Risk Alert Documentation
risk_alert_docs = {
    "list": extend_schema(
        summary="ሁሉንም የሪስክ አሌርቶች ዝርዝር ያሳያል",
        parameters=[
            OpenApiParameter("risk_level", type=OpenApiTypes.STR, description="HIGH, MEDIUM, LOW"),
            OpenApiParameter("resolution_status", type=OpenApiTypes.STR, description="PENDING, RESOLVED, DISMISSED"),
        ]
    ),
    "patch": extend_schema(
        summary="የሪስክ አሌርት ሁኔታን ለመቀየር (ለምሳሌ RESOLVED ለማድረግ)",
        request=RiskAlertSerializer,
        responses={200: RiskAlertSerializer}
    )
}

# 3. Timeline Documentation
timeline_docs = extend_schema(
    summary="የካምፔይን ሂደቶችን (Timeline) ያሳያል",
    description="አንድ ካምፔይን ከጅምሩ እስከ መጨረሻው ያለፈባቸውን ደረጃዎች ለህዝብ ግልጽ በሆነ መልኩ ያቀርባል።",
    parameters=[
        OpenApiParameter(
            name='campaign_id', 
            type=OpenApiTypes.INT, 
            location=OpenApiParameter.QUERY, 
            description='ለአንድ የተወሰነ ካምፔይን ብቻ ታይምላይን ለማግኘት IDውን ይላኩ።',
            required=False
        )
    ],
    responses={200: TimelineSerializer(many=True)}
)