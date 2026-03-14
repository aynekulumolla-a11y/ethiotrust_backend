from rest_framework import viewsets, permissions
from .models import AuditLog, RiskAlert, TransparencyTimeline
from .serializers import AuditLogSerializer, RiskAlertSerializer, TimelineSerializer
from drf_spectacular.utils import extend_schema_view, extend_schema
from .schema import audit_log_list_docs, risk_alert_docs, timeline_docs

# ከ identity ሞጁል ያንተን ፐርሚሽኖች እናስገባለን
from identity.permissions import IsMFAEnforced, IsIdentityClean

@extend_schema_view(
    list=audit_log_list_docs,
    retrieve=extend_schema(summary="አንድን ኦዲት በዝርዝር ማሳያ")
)
class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    EthioTrust አድሚኖች ብቻ የኦዲት መዝገቦችን እንዲያዩ።
    ለደህንነት ሲባል MFA የግድ መሆን አለበት።
    """
    queryset = AuditLog.objects.all().order_by('-created_at')
    serializer_class = AuditLogSerializer
    # IsAdminUser (Superuser/Staff) እና MFA መኖሩን እናረጋግጣለን
    permission_classes = [permissions.IsAdminUser, IsMFAEnforced]

@extend_schema_view(
    list=risk_alert_docs["list"],
    partial_update=risk_alert_docs["patch"]
)
class RiskAlertViewSet(viewsets.ModelViewSet):
    """
    የሪስክ አሌርቶችን ለማየት እና እርምጃ ለመውሰድ።
    """
    queryset = RiskAlert.objects.all().order_by('-created_at')
    serializer_class = RiskAlertSerializer
    permission_classes = [permissions.IsAdminUser, IsMFAEnforced, IsIdentityClean]
    
    filterset_fields = ['risk_level', 'resolution_status', 'alert_type']

@extend_schema_view(
    list=timeline_docs
)
class TimelineViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ለካምፔይን ታይምላይን (ይህ ለሁሉም PUBLIC ነው)።
    """
    queryset = TransparencyTimeline.objects.filter(visibility='PUBLIC').order_by('-created_at')
    serializer_class = TimelineSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        campaign_id = self.request.query_params.get('campaign_id')
        if campaign_id:
            return self.queryset.filter(campaign_id=campaign_id)
        return self.queryset