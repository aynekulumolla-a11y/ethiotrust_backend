from django.contrib import admin
from .models import (
    Campaign, CampaignCategory, CategoryRequirement, 
    DocumentEvidence, OCRResult, ProofOfDelivery, PodReport
)

# 1. Category Requirement ለካቴጎሪው እንደ ዝርዝር (Inline) እንዲታይ
class CategoryRequirementInline(admin.TabularInline):
    model = CategoryRequirement
    extra = 1

@admin.register(CampaignCategory)
class CampaignCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active', 'ocr_template_id', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name',)
    inlines = [CategoryRequirementInline]

# 2. Document Evidence በካምፔይኑ ስር ሆኖ እንዲታይ
class DocumentEvidenceInline(admin.StackedInline):
    model = DocumentEvidence
    extra = 0
    readonly_fields = ('file_hash', 'file_type', 'uploaded_at')

@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'category', 'status', 'goal_amount', 'current_balance', 'created_at')
    list_filter = ('status', 'category', 'created_at')
    search_fields = ('title', 'user__username', 'user__email')
    readonly_fields = ('current_balance', 'created_at', 'updated_at')
    raw_id_fields = ('user', 'ngo', 'reviewed_by') # ለፈጣን ፍለጋ (Performance)
    inlines = [DocumentEvidenceInline]
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('user', 'ngo', 'category', 'title', 'description')
        }),
        ('Financials', {
            'fields': ('goal_amount', 'current_balance', 'end_date')
        }),
        ('Status & Review', {
            'fields': ('status', 'disbursed_at', 'reviewed_by', 'review_notes', 'pod_submitted')
        }),
    )

@admin.register(DocumentEvidence)
class DocumentEvidenceAdmin(admin.ModelAdmin):
    list_display = ('campaign', 'requirement', 'file_type', 'uploaded_at')
    readonly_fields = ('file_hash', 'file_type', 'uploaded_at')
    list_filter = ('file_type', 'uploaded_at')

@admin.register(OCRResult)
class OCRResultAdmin(admin.ModelAdmin):
    list_display = ('evidence', 'confidence_score', 'has_hospital_stamp', 'is_fraudulent', 'processed_at')
    list_filter = ('is_fraudulent', 'has_hospital_stamp', 'processed_at')
    readonly_fields = ('processed_at',)
    
    # የ JSON ዳታውን በቀላሉ ለማየት
    def get_readonly_fields(self, request, obj=None):
        if obj: return self.readonly_fields + ('extracted_json',)
        return self.readonly_fields

@admin.register(ProofOfDelivery)
class ProofOfDeliveryAdmin(admin.ModelAdmin):
    list_display = ('campaign', 'ngo', 'report_count', 'is_under_investigation', 'submission_date')
    list_filter = ('is_under_investigation', 'submission_date')
    search_fields = ('campaign__title', 'ngo__name')
    readonly_fields = ('submission_date',)

@admin.register(PodReport)
class PodReportAdmin(admin.ModelAdmin):
    list_display = ('pod', 'user', 'reported_at')
    search_fields = ('reason', 'user__username')
    readonly_fields = ('reported_at',)