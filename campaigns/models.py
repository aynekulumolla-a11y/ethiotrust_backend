from django.db import models
from django.utils import timezone
from core.constants import FIELD_LIMITS, COMPLIANCE
from identity.models import User, NGO
from django.conf import settings
from core import constants as C  
import hashlib
from django.core.validators import FileExtensionValidator

class Campaign(models.Model):
    # በ constants.py (CAMPAIGN_STATUS) ላይ የተገለጹትን ሁኔታዎች ለመጠቀም
    class CampaignStatus(models.TextChoices):
        PENDING = C.CAMPAIGN_STATUS['PENDING'], 'Pending Review'
        PENDING_MANUAL = C.CAMPAIGN_STATUS['PENDING_MANUAL'], 'Pending Manual Review'
        OCR_VERIFIED = C.CAMPAIGN_STATUS['OCR_VERIFIED'], 'OCR Verified'
        LIVE = C.CAMPAIGN_STATUS['LIVE'], 'Live'
        REJECTED = C.CAMPAIGN_STATUS['REJECTED'], 'Rejected'
        COMPLETED = C.CAMPAIGN_STATUS['COMPLETED'], 'Completed'
        LOCKED = C.CAMPAIGN_STATUS['LOCKED'], 'Locked'

    # --- ተጠቃሚው የሚሞላቸው (User Inputs) ---
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='campaigns'
    )
    
    ngo = models.ForeignKey(
        NGO, 
        on_delete=models.PROTECT, 
        related_name='sponsored_campaigns'
    )
    category = models.ForeignKey(
        'CampaignCategory', 
        on_delete=models.PROTECT
    )
    
    title = models.CharField(max_length=C.FIELD_LIMITS['NAME']) # ከ Constants የተወሰደ
    description = models.TextField()
    goal_amount = models.DecimalField(max_digits=15, decimal_places=2)
    end_date = models.DateTimeField() # የልገሳው ማብቂያ ጊዜ

    # --- ሲስተሙ በራሱ የሚሞላቸው (System-Generated) ---
    current_balance = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0.00
    )
    status = models.CharField(
        max_length=20, 
        choices=CampaignStatus.choices, 
        default=CampaignStatus.PENDING
    )
    
    # የ30 ቀን ቆጠራ መጀመሪያ (Chapter 3.4.2.7)
    disbursed_at = models.DateTimeField(null=True, blank=True)
    
    pod_submitted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_campaigns'
        # ያንን 'limit_choices_to' የሚለውን መስመር ሙሉ በሙሉ አጥፋው!
    )
    
    review_notes = models.TextField(
        null=True, 
        blank=True, 
        help_text="NGOው ካምፔይኑን ሲቀበል ወይም ውድቅ ሲያደርግ የሚጽፈው ማብራሪያ"
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_campaigns',
        verbose_name="Assigned Reviewer",
        help_text="ይህንን ካምፔይን ለመገምገም ኃላፊነት የወሰደው የ NGO ሰራተኛ"
    )

    # 2. Review የተጀመረበት ሰዓት (ለ Performance Tracking)
    review_started_at = models.DateTimeField(
        null=True, 
        blank=True,
        verbose_name="Review Started At"
    )

    # 3. ማን እንዳጸደቀው (ለኦዲት)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_campaigns'
    )
    is_high_risk = models.BooleanField(
        default=False,
        help_text="OCR ላይ ችግር ሲገኝ በራስ-ሰር True ይሆናል"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    # 4. ውድቅ ከተደረገ ምክንያቱን መያዣ
    rejection_reason = models.TextField(null=True, blank=True)

    class Meta:
        # Chapter 4 (4.1.1) ላይ የተጠቀሱት ትክክለኛ የኢንዴክስ ስሞች
        indexes = [
            models.Index(fields=['status'], name=C.DB_INDEXES['CAMPAIGN_FEED']),
            models.Index(fields=['disbursed_at'], name=C.DB_INDEXES['POD_DEADLINE']),
        ]

    def __str__(self):
        return self.title
class CampaignCategory(models.Model):
    # 'name' የሚለውን ለቀላል አጠቃቀም እንጠቀም (በ Serializer ላይ ስላለው)
    name = models.CharField(
        max_length=C.FIELD_LIMITS['NAME'], 
        unique=True, 
        verbose_name="Category Name"
    )
    description = models.CharField(
        max_length=C.FIELD_LIMITS['ADDRESS'], # ረዘም ያለ መግለጫ
        verbose_name="Short Description"
    )
    is_active = models.BooleanField(
        default=True, 
        help_text="Allows disabling categories without deleting data history."
    )
    # በ Chapter 3.4.2.8 የተጠቀሰው OCR Template ID (ካስፈለገ)
    # እያንዳንዱ ዘርፍ የተለየ የ OCR አነባበብ ሊኖረው ስለሚችል
    ocr_template_id = models.CharField(
        max_length=50, 
        null=True, 
        blank=True,
        help_text="The ID used by the OCR engine for this specific sector."
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Campaign Categories"
        ordering = ['name']

    def __str__(self):
        return self.name
class CategoryRequirement(models.Model):
    # 1. Category ግንኙነት
    category = models.ForeignKey(
        'CampaignCategory', 
        on_delete=models.CASCADE, 
        related_name='requirements'
    )

    # 2. የሰነዱ ስም
    # FIELD_LIMITS['NAME'] (255) በመጠቀም ወጥ የሆነ ርዝመት እንዲኖረው እናደርጋለን
    document_name = models.CharField(
        max_length=C.FIELD_LIMITS['NAME'], 
        verbose_name="Document Name",
        help_text="ምሳሌ፡ 'የሆስፒታል ማጣቀሻ ወረቀት' ወይም 'የቀበሌ ድጋፍ ደብዳቤ'"
    ) 
    
    # 3. የግዴታ መሆን አለመሆኑ
    is_mandatory = models.BooleanField(
        default=True,
        help_text="ይህ ካምፔይኑ ያለዚህ ሰነድ ወደ NGO ሪቪው እንዳያልፍ ይከለክላል"
    )
    
    # 4. የ OCR መለያ (ከ Chapter 3.1.2 VOM ጋር የተያያዘ)
    # የ ID ርዝመቱን በ FIELD_LIMITS['ID_NUMBER'] (100) መገደብ እንችላለን
    ocr_template_id = models.CharField(
        max_length=C.FIELD_LIMITS['ID_NUMBER'], 
        null=True, 
        blank=True,
        help_text="ለአውቶሜትድ ማጣራት የሚያገለግል የ OCR ቴምፕሌት መለያ"
    )
    ocr_keywords = models.TextField(
        null=True, 
        blank=True,
        help_text="ለዚህ ሰነድ OCR ሊፈልጋቸው የሚገቡ ቃላት (በኮማ ይለዩ)። ምሳሌ፡ 'Hospital, የታካሚ ስም, ማህተም'"
    )

    class Meta:
        verbose_name = "Category Requirement"
        verbose_name_plural = "Category Requirements"
        # በአንድ ካቴጎሪ ስር አንድ አይነት የሰነድ ስም እንዳይደገም መከላከል
        unique_together = ('category', 'document_name')

    def __str__(self):
        return f"{self.category.name} - {self.document_name}"
    


class DocumentEvidence(models.Model):
    campaign = models.ForeignKey(
        'Campaign', 
        on_delete=models.CASCADE, 
        related_name='evidences'
    )
    
    requirement = models.ForeignKey(
        'CategoryRequirement', 
        on_delete=models.PROTECT, 
        related_name='submitted_evidences'
    )
    
    # --- ማሻሻያ 1፡ Upload Path እና Validators ---
    file = models.FileField(
        upload_to='campaigns/evidence/', # ለብቻው እንዲቀመጥ
        validators=[
            FileExtensionValidator(
                allowed_extensions=C.STORAGE['ALLOWED_EXTENSIONS'] # ['pdf', 'jpg', 'jpeg', 'png']
            )
        ]
    )
    
    file_hash = models.CharField(
        max_length=64, 
        editable=False,
        db_index=True 
    )
    
    file_type = models.CharField(
        max_length=10, 
        editable=False
    )
    
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Evidence for {self.campaign.title} ({self.file_type})"
    def save(self, *args, **kwargs):
        # ሃሽ መፍጠሩ የዳታ ኢንቴግሪቲ (Integrity) ስራ ስለሆነ እዚህ መቆየቱ ስህተት አይደለም
        if not self.file_hash:
            sha256_hash = hashlib.sha256()
            for chunk in self.file.chunks():
                sha256_hash.update(chunk)
            self.file_hash = sha256_hash.hexdigest()
            self.file_type = self.file.name.split('.')[-1].upper()
            
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "Document Evidence"
        verbose_name_plural = "Document Evidences"

    def __str__(self):
        return f"Evidence for {self.campaign.id} - {self.requirement.document_name}"

class OCRResult(models.Model):
    # 1. ከማስረጃው (Evidence) ጋር ያለ ግንኙነት
    evidence = models.ForeignKey(
        'DocumentEvidence', 
        on_delete=models.CASCADE, 
        related_name='ocr_results'
    )
    
    # 2. የተገኘው መረጃ (Structured JSON)
    # 3.4.2.11: PostgreSQL JSONB ለተለዋዋጭ ዳታ ተመራጭ ነው
    extracted_json = models.JSONField(
        verbose_name="Extracted Fields",
        help_text="Hospital Name, Diagnosis, and other fields in JSON format."
    )
    
    # 3. ትክክለኛነት መለኪያ (Confidence Score)
    # ከ constants.OCR_CONFIG['MIN_CONFIDENCE'] ጋር በሰርቪስ ላይ ይነጻጸራል
    confidence_score = models.DecimalField(
        max_digits=3, 
        decimal_places=2,
        help_text="Accuracy probability (0.00 to 1.00)."
    )
    
    # 4. የማረጋገጫ ምልክቶች (Visual Flags)
    # በ constants.OCR_CONFIG['STAMP_REQUIRED'] መሰረት በሰርቪስ ላይ ቼክ ይደረጋል
    has_hospital_stamp = models.BooleanField(
        default=False,
        verbose_name="Stamp Detected"
    )
    
    # 5. የማጭበርበር ጥርጣሬ (Fraud Detection)
    is_fraudulent = models.BooleanField(
        default=False,
        help_text="Flagged if patterns of forgery are detected."
    )
    
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "OCR Result"
        verbose_name_plural = "OCR Results"
        # በጊዜ ቅደም ተከተል እንዲቀመጡ (አዲስ ውጤት መጀመሪያ)
        ordering = ['-processed_at']

    def __str__(self):
        return f"OCR for Evidence {self.evidence.id} (Score: {self.confidence_score})"
    

   


class ProofOfDelivery(models.Model):
    campaign = models.ForeignKey('Campaign', on_delete=models.CASCADE, related_name='pods')
    ngo = models.ForeignKey('identity.NGO', on_delete=models.PROTECT, related_name='submitted_pods')
    
    evidence_url = models.FileField(
        upload_to=C.STORAGE['POD_DIR'],
        help_text="ማስረጃው (ደረሰኝ፣ ፎቶ...) ለህዝብ ግልጽ ሆኖ ይቀመጣል"
    )
    submission_date = models.DateTimeField(auto_now_add=True)
    
    # ሪፖርት የተደረገበትን ብዛት በቀላሉ ለመቁጠር
    report_count = models.PositiveIntegerField(default=0)
    
    # ምርመራ ሁኔታ
    is_under_investigation = models.BooleanField(default=False)
    investigated_by = models.ForeignKey(
        'identity.User', on_delete=models.SET_NULL, null=True, blank=True, 
        related_name='investigated_pods'
    )
    admin_notes = models.TextField(null=True, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='uploaded_pods',
        limit_choices_to={'role': C.ROLES['ACCOUNTANT']} # አካውንታንት ብቻ
    )

    class Meta:
        verbose_name = "Proof of Delivery"
        verbose_name_plural = "Proofs of Delivery"

    def __str__(self):
        return f"PoD for {self.campaign.id} - Reports: {self.report_count}"


class PodReport(models.Model):
    """ተጠቃሚዎች ቅሬታቸውን ምክንያቱ ጋር የሚያስቀምጡበት ቴብል"""
    pod = models.ForeignKey(
        'ProofOfDelivery', 
        on_delete=models.CASCADE, 
        related_name='reports'
    )
    user = models.ForeignKey(
        'identity.User', 
        on_delete=models.CASCADE,
        help_text="ሪፖርት ያደረገው ተጠቃሚ"
    )
    
    # አንተ የፈለግከው ወሳኝ ፊልድ
    reason = models.TextField(
        verbose_name="የሪፖርት ምክንያት",
        help_text="ለምን ሪፖርት እንዳደረጉ እዚህ ይግለጹ"
    )
    
    reported_at = models.DateTimeField(auto_now_add=True)
    

    class Meta:
        # አንድ ተጠቃሚ አንድን PoD ከአንድ ጊዜ በላይ ሪፖርት እንዳያደርግ መከላከያ
        unique_together = ('pod', 'user')

    def __str__(self):
        return f"Report by {self.user.username} on PoD {self.pod.id}"