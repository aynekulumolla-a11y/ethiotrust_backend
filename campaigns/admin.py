from django.contrib import admin
from django.utils.html import format_html
from django.db.models import Count
from .models import (
    Campaign, CampaignCategory, CategoryRequirement, 
    DocumentEvidence, OCRResult, ProofOfDelivery, PodReport
)

# --- Helpers ---
def get_status_color(status):
    colors = {
        'PENDING': '#f39c12',     # Orange
        'LIVE': '#27ae60',        # Green
        'COMPLETED': '#2980b9',   # Blue
        'LOCKED': '#c0392b',      # Red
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
        return obj.campaign_set.count() # ስንት ካምፔይን እንዳለው ለማየት
    campaign_count.short_description = "Total Campaigns"

@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    # 1. በከለር የተለየ ስታተስ ለማሳየት
    def colored_status(self, obj):
        return format_html(
            '<span style="color: white; background-color: {}; padding: 3px 10px; border-radius: 10px;">{}</span>',
            get_status_color(obj.status),
            obj.get_status_display()
        )
    colored_status.short_description = 'Status'

    # 2. የገንዘቡን አሰባሰብ በፐርሰንት ለማሳየት
    def progress_bar(self, obj):
        if obj.goal_amount > 0:
            percentage = min(int((obj.current_balance / obj.goal_amount) * 100), 100)
        else:
            percentage = 0
        return format_html(
            '<progress value="{}" max="100" style="width:100px;"></progress> {}%',
            percentage, percentage
        )
    progress_bar.short_description = 'Fundraising Progress'

    # 3. ወደ ተጠቃሚው የሚወስድ ሊንክ
    def user_link(self, obj):
        if obj.user:
            # እዚህ ጋር .username የነበረውን ወደ .email ቀይሬዋለሁ
            # ሞዴልህ ላይ ስሙ ሌላ ከሆነ (ለምሳሌ phone_number) እሱን ተጠቀም
            display_name = getattr(obj.user, 'email', str(obj.user)) 
            return format_html(
                '<a href="/admin/identity/user/{}/change/">{}</a>', 
                obj.user.pk, 
                display_name
            )
        return "No User"
    user_link.short_description = 'Owner'

    # --- እነዚህ ሜተዶች ከላይ መኖራቸውን ካረጋገጥን በኋላ ዝርዝሩን እዚህ እናስቀምጣለን ---
    list_display = ('title', 'user_link', 'category', 'colored_status', 'goal_amount', 'progress_bar')
    list_filter = ('status', 'category', 'is_high_risk')
    search_fields = ('title', 'user__username')
    inlines = [DocumentEvidenceInline]
@admin.register(OCRResult)
class OCRResultAdmin(admin.ModelAdmin):
    list_display = ('evidence', 'confidence_score', 'fraud_badge', 'processed_at')
    
    def fraud_badge(self, obj):
        if obj.is_fraudulent:
            return format_html('<b style="color:red;">⚠️ FRAUD DETECTED</b>')
        return format_html('<b style="color:green;">✅ CLEAR</b>')