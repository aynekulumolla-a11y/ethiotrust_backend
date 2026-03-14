import logging
from .models import AuditLog, RiskAlert, ComplianceAudit, TransparencyTimeline
from django.db import transaction

logger = logging.getLogger(__name__)

class AuditService:
    """
    Centralized Audit Service for EthioTrust.
    Handles Security Logging, Risk Alerts, and Compliance History.
    """

    @staticmethod
    def log_action(actor, action_type, table_name, target_id=None, old_val=None, new_val=None, ip=None, trace_id=None):
        """
        መሰረታዊ የኦዲት መዝገብ ይፈጥራል። 
        Identity Module ውስጥ ካለው trace_id (uuid) ጋር ይተሳሰራል።
        """
        try:
            return AuditLog.objects.create(
                #uuid=trace_id,  # በ Identity የተመነጨው ID (Trace ID)
                actor=actor,
                action_type=action_type,
                affected_table=table_name,
                target_id=target_id,
                ip_address=ip,
                old_value=old_val,
                new_value=new_val
            )
        except Exception as e:
            logger.error(f"Audit Logging Failed: {str(e)}")
            return None

    @staticmethod
    def create_risk_alert(campaign, alert_type, risk_level, description, ocr_result=None):
        """ለ Fraud Detection ቀይ መብራት ያበራል።"""
        return RiskAlert.objects.create(
            campaign=campaign,
            alert_type=alert_type,
            risk_level=risk_level,
            ocr_result=ocr_result,
            admin_notes=description
        )

    @staticmethod
    @transaction.atomic
    def log_compliance_event(ngo, action, reason, automated=True):
        """የ NGO እገዳ ወይም መልቀቅ ታሪክን ይመዘግባል።"""
        return ComplianceAudit.objects.create(
            ngo=ngo,
            action_taken=action,
            reason=reason,
            automated=automated
        )

    @staticmethod
    def add_to_timeline(campaign, event_type, description, visibility='PUBLIC'):
        """ለለጋሾች ግልጽነት መረጃን በታይምላይን ላይ ይጨምራል።"""
        return TransparencyTimeline.objects.create(
            campaign=campaign,
            event_type=event_type,
            description=description,
            visibility=visibility
        )