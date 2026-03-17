from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from .models import (
    Campaign, CampaignCategory, CategoryRequirement, 
    DocumentEvidence, OCRResult, ProofOfDelivery, PodReport
)

# --- Helpers ---
def get_status_color(status):
    """Returns a specific hex color based on campaign status."""
    colors = {
        'PENDING': '#f39c12',     # Orange
        'LIVE': '#27ae60',        # Green
        'COMPLETED': '#2980b9',   # Blue
        'LOCKED': '#c0392b',      # Red
        'REJECTED': '#7f8c8d',    # Grey
    }
    return colors.get(status, '#7f8c8d')

# --- Inlines ---
class CategoryRequirementInline(admin.TabularInline):
    model = CategoryRequirement
    extra = 1

class DocumentEvidenceInline(admin.StackedInline):
    model = DocumentEvidence
    extra = 0
    readonly_fields = ('file_hash', 'file_type', 'uploaded_at')

# --- Admin Classes ---

@admin.register(CampaignCategory)
class CampaignCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active', 'campaign_count', 'created_at')
    inlines = [CategoryRequirementInline]

    def campaign_count(self, obj):
        return obj.campaign_set.count()
    campaign_count.short_description = "Total Campaigns"

@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    def colored_status(self, obj):
        return format_html(
            '<span style="color: white; background-color: {}; padding: 3px 10px; border-radius: 10px; font-weight: bold;">{}</span>',
            get_status_color(obj.status),
            obj.get_status_display()
        )
    colored_status.short_description = 'Status'

    def progress_bar(self, obj):
        percentage = min(int((obj.current_balance / obj.goal_amount) * 100), 100) if obj.goal_amount > 0 else 0
        return format_html(
            '<div style="width: 100px; background: #eee; border-radius: 3px;">'
            '<div style="width: {}px; background: #27ae60; height: 10px; border-radius: 3px;"></div>'
            '</div> {}%', percentage, percentage
        )
    progress_bar.short_description = 'Progress'

    def owner_link(self, obj):
        if obj.user:
            url = reverse('admin:identity_user_change', args=[obj.user.pk])
            return format_html('<a href="{}">{}</a>', url, obj.user.email)
        return "N/A"
    owner_link.short_description = 'Owner'

    list_display = ('title', 'owner_link', 'category', 'colored_status', 'goal_amount', 'progress_bar')
    list_filter = ('status', 'category', 'is_high_risk', 'created_at')
    search_fields = ('title', 'user__email', 'ngo__ngo_name')
    readonly_fields = ('current_balance', 'created_at', 'updated_at')
    inlines = [DocumentEvidenceInline]

@admin.register(OCRResult)
class OCRResultAdmin(admin.ModelAdmin):
    list_display = ('evidence', 'confidence_score', 'fraud_badge', 'processed_at')
    list_filter = ('is_fraudulent', 'has_hospital_stamp')
    
    def fraud_badge(self, obj):
        if obj.is_fraudulent:
            return format_html('<span style="color:red; font-weight:bold;">⚠️ FRAUD DETECTED</span>')
        return format_html('<span style="color:green; font-weight:bold;">✅ CLEAR</span>')
    fraud_badge.short_description = "Security Status"

@admin.register(ProofOfDelivery)
class ProofOfDeliveryAdmin(admin.ModelAdmin):
    list_display = ('campaign', 'ngo', 'report_count', 'is_under_investigation', 'submission_date')
    list_filter = ('is_under_investigation', 'submission_date')
    search_fields = ('campaign__title', 'ngo__ngo_name')

@admin.register(PodReport)
class PodReportAdmin(admin.ModelAdmin):
    list_display = ('user', 'pod', 'reason_excerpt', 'reported_at')
    
    def reason_excerpt(self, obj):
        return obj.reason[:50] + "..." if len(obj.reason) > 50 else obj.reason
    reason_excerpt.short_description = "Report Reason"