from django.db import models
from django.conf import settings
from core.models import TimeStampedModel, UUIDModel

class AuditLog(TimeStampedModel, UUIDModel):
    """
    AUDIT_LOG Table - Section 3.4.2.17
    The internal, immutable security tracker for forensic purposes.
    """
    audit_id = models.BigAutoField(primary_key=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='audit_logs',
        null=True
    )
    action_type = models.CharField(max_length=255) 
    affected_table = models.CharField(max_length=50) 
    target_id = models.BigIntegerField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(unpack_ipv4=True, null=True, blank=True)
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = 'AUDIT_LOG'
        ordering = ['-created_at']

    def __str__(self):
        name = getattr(self.actor, 'full_name', self.actor.email)
        return f"{self.action_type} by {name}"

class RiskAlert(TimeStampedModel, UUIDModel):
    """
    RISK_ALERT Table - Section 3.4.2.12
    The automated "red flag" system (FR-3.4) for fraud detection.
    """
    class RiskLevel(models.TextChoices):
        LOW = 'LOW', 'Low'
        MEDIUM = 'MEDIUM', 'Medium'
        HIGH = 'HIGH', 'High' 

    class ResolutionStatus(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        INVESTIGATING = 'INVESTIGATING', 'Investigating'
        DISMISSED = 'DISMISSED', 'Dismissed'
        RESOLVED = 'RESOLVED', 'Resolved'

    alert_id = models.BigAutoField(primary_key=True)
    campaign = models.ForeignKey(
        'campaigns.Campaign', 
        on_delete=models.CASCADE, 
        related_name='risk_alerts',
        null=True, 
        blank=True  
    )
    ocr_result = models.ForeignKey(
        'campaigns.OCRResult', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='triggered_alerts'
    )
    alert_type = models.CharField(max_length=50) 
    risk_level = models.CharField(max_length=10, choices=RiskLevel.choices, default=RiskLevel.LOW)
    resolution_status = models.CharField(max_length=20, choices=ResolutionStatus.choices, default=ResolutionStatus.OPEN)
    admin_notes = models.TextField(null=True, blank=True) 

    class Meta:
        db_table = 'RISK_ALERT'
        ordering = ['-created_at']

class ComplianceAudit(TimeStampedModel):
    """
    NGO Compliance Tracker for the "Midnight Policeman".
    """
    audit_id = models.BigAutoField(primary_key=True)
    ngo = models.ForeignKey('identity.NGO', on_delete=models.CASCADE, related_name='compliance_history')
    action_taken = models.CharField(max_length=50) # 'LOCKED' or 'UNLOCKED'
    reason = models.TextField() 
    automated = models.BooleanField(default=True)

    class Meta:
        db_table = 'COMPLIANCE_AUDIT'

class TransparencyTimeline(TimeStampedModel, UUIDModel):
    """
    TRANSPARENCY_TIMELINE Table - Section 3.4.2.16
    The "Story of the Funds" - A public, real-time log.
    """
    timeline_id = models.BigAutoField(primary_key=True)
    campaign = models.ForeignKey('campaigns.Campaign', on_delete=models.CASCADE, related_name='timeline_events')
    event_type = models.CharField(max_length=50) 
    description = models.TextField() 
    visibility = models.CharField(
        max_length=20, 
        choices=[('PUBLIC', 'Public'), ('DONOR_ONLY', 'Donor-Only')], 
        default='PUBLIC'
    )

    class Meta:
        db_table = 'TRANSPARENCY_TIMELINE'
        ordering = ['-created_at']