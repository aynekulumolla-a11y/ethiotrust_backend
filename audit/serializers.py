from rest_framework import serializers
from .models import AuditLog, RiskAlert, TransparencyTimeline

class AuditLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.ReadOnlyField(source='actor.full_name')
    
    class Meta:
        model = AuditLog
        fields = [
            'audit_id', 'actor', 'actor_name', 'action_type', 
            'affected_table', 'target_id', 'ip_address', 
            'old_value', 'new_value', 'created_at'
        ]

class RiskAlertSerializer(serializers.ModelSerializer):
    campaign_title = serializers.ReadOnlyField(source='campaign.title')
    
    class Meta:
        model = RiskAlert
        fields = [
            'alert_id', 'campaign', 'campaign_title', 'alert_type', 
            'risk_level', 'resolution_status', 'admin_notes', 'created_at'
        ]

class TimelineSerializer(serializers.ModelSerializer):
    class Meta:
        model = TransparencyTimeline
        fields = ['timeline_id', 'event_type', 'description', 'visibility', 'created_at']