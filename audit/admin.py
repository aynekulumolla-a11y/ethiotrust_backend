from django.contrib import admin
from .models import AuditLog, RiskAlert, ComplianceAudit, TransparencyTimeline

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('audit_id', 'actor', 'action_type', 'affected_table', 'target_id', 'created_at')
    list_filter = ('action_type', 'affected_table', 'created_at')
    search_fields = ('actor__email', 'actor__full_name', 'action_type', 'affected_table')
    readonly_fields = ('created_at', 'updated_at', 'old_value', 'new_value', 'ip_address')
    
    def has_add_permission(self, request):
        # Audit logs immutable መሆን ስላለባቸው በአድሚን ፓነል መጨመር አይቻልም
        return False

    def has_delete_permission(self, request, obj=None):
        # ታሪክ እንዳይጠፋ ኦዲት ሎግ መቼም መሰረዝ የለበትም
        return False

@admin.register(RiskAlert)
class RiskAlertAdmin(admin.ModelAdmin):
    list_display = ('alert_id', 'campaign', 'risk_level', 'resolution_status', 'alert_type', 'created_at')
    list_filter = ('risk_level', 'resolution_status', 'alert_type', 'created_at')
    search_fields = ('campaign__title', 'alert_type', 'admin_notes')
    list_editable = ('resolution_status', 'risk_level')
    ordering = ['-created_at']

@admin.register(ComplianceAudit)
class ComplianceAuditAdmin(admin.ModelAdmin):
    list_display = ('audit_id', 'ngo', 'action_taken', 'automated', 'created_at')
    list_filter = ('action_taken', 'automated', 'created_at')
    search_fields = ('ngo__org_name', 'reason')
    readonly_fields = ('created_at',)

@admin.register(TransparencyTimeline)
class TransparencyTimelineAdmin(admin.ModelAdmin):
    list_display = ('timeline_id', 'campaign', 'event_type', 'visibility', 'created_at')
    list_filter = ('visibility', 'event_type', 'created_at')
    search_fields = ('campaign__title', 'description')
    list_editable = ('visibility',)