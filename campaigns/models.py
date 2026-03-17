from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from core import constants as C

class Campaign(models.Model):
    """
    Core model representing a fundraising initiative. 
    Implements compliance rules from SRS Chapter 3 & 4.
    """
    class CampaignStatus(models.TextChoices):
        PENDING = C.CAMPAIGN_STATUS['PENDING'], 'Pending Review'
        PENDING_MANUAL = C.CAMPAIGN_STATUS['PENDING_MANUAL'], 'Pending Manual Review'
        OCR_VERIFIED = C.CAMPAIGN_STATUS['OCR_VERIFIED'], 'OCR Verified'
        LIVE = C.CAMPAIGN_STATUS['LIVE'], 'Live'
        REJECTED = C.CAMPAIGN_STATUS['REJECTED'], 'Rejected'
        COMPLETED = C.CAMPAIGN_STATUS['COMPLETED'], 'Completed'
        LOCKED = C.CAMPAIGN_STATUS['LOCKED'], 'Locked'

    # --- Ownership & Categorization ---
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='campaigns',
        help_text="The beneficiary or individual starting the campaign."
    )
    ngo = models.ForeignKey(
        'identity.NGO', 
        on_delete=models.PROTECT, 
        related_name='sponsored_campaigns',
        help_text="The NGO responsible for auditing this campaign."
    )
    category = models.ForeignKey(
        'CampaignCategory', 
        on_delete=models.PROTECT
    )
    
    # --- Content & Financials ---
    title = models.CharField(max_length=C.FIELD_LIMITS['NAME'])
    description = models.TextField()
    goal_amount = models.DecimalField(
        max_digits=15, 
        decimal_places=2,
        validators=[MinValueValidator(0.01)]
    )
    current_balance = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0.00
    )
    end_date = models.DateTimeField(help_text="When the donation period ends.")

    # --- Workflow & Compliance ---
    status = models.CharField(
        max_length=20, 
        choices=CampaignStatus.choices, 
        default=CampaignStatus.PENDING
    )
    is_high_risk = models.BooleanField(
        default=False,
        help_text="Flagged automatically if OCR issues are detected."
    )
    pod_submitted = models.BooleanField(
        default=False,
        help_text="True if Proof of Donation is uploaded."
    )
    disbursed_at = models.DateTimeField(
        null=True, 
        blank=True,
        help_text="Timestamp when funds were released. Starts the 30-day POD countdown."
    )
    
    # --- Review & Audit Trail ---
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_campaigns',
        verbose_name="Assigned Reviewer"
    )
    review_started_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_campaigns'
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_campaigns'
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(null=True, blank=True)
    review_notes = models.TextField(null=True, blank=True)

    # --- Timestamps ---
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['status'], name=C.DB_INDEXES['CAMPAIGN_FEED']),
            models.Index(fields=['disbursed_at'], name=C.DB_INDEXES['POD_DEADLINE']),
        ]

    def __str__(self):
        return self.title


class CampaignCategory(models.Model):
    """Classification for campaigns, defining OCR templates per sector."""
    name = models.CharField(
        max_length=C.FIELD_LIMITS['NAME'], 
        unique=True
    )
    description = models.CharField(max_length=C.FIELD_LIMITS['ADDRESS'])
    is_active = models.BooleanField(default=True)
    ocr_template_id = models.CharField(
        max_length=50, 
        null=True, 
        blank=True,
        help_text="ID for sector-specific document verification."
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Campaign Categories"
        ordering = ['name']

    def __str__(self):
        return self.name
    
import hashlib
from django.db import models
from django.core.validators import FileExtensionValidator
from core import constants as C

class CategoryRequirement(models.Model):
    """
    Defines mandatory and optional documents needed for each campaign category.
    Links to OCR templates as per SRS Section 3.1.2.
    """
    category = models.ForeignKey(
        'CampaignCategory', 
        on_delete=models.CASCADE, 
        related_name='requirements'
    )
    document_name = models.CharField(
        max_length=C.FIELD_LIMITS['NAME'], 
        verbose_name="Document Name",
        help_text="e.g., 'Hospital Referral' or 'Local Support Letter'"
    ) 
    is_mandatory = models.BooleanField(
        default=True,
        help_text="If True, the campaign cannot proceed to review without this document."
    )
    ocr_template_id = models.CharField(
        max_length=C.FIELD_LIMITS['ID_NUMBER'], 
        null=True, 
        blank=True,
        help_text="Template ID for automated verification."
    )
    ocr_keywords = models.TextField(
        null=True, 
        blank=True,
        help_text="Comma-separated keywords for OCR validation (e.g., Hospital, Patient Name)."
    )

    class Meta:
        verbose_name = "Category Requirement"
        verbose_name_plural = "Category Requirements"
        unique_together = ('category', 'document_name')

    def __str__(self):
        return f"{self.category.name} - {self.document_name}"


class DocumentEvidence(models.Model):
    """
    Stores uploaded documents for a specific campaign.
    Implements SHA-256 hashing for file integrity and deduplication.
    """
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
    file = models.FileField(
        upload_to='campaigns/evidence/',
        validators=[
            FileExtensionValidator(
                allowed_extensions=C.STORAGE['ALLOWED_EXTENSIONS']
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

    def save(self, *args, **kwargs):
        """Automatically generate SHA-256 hash and file type on first save."""
        if not self.file_hash:
            sha256_hash = hashlib.sha256()
            # Processing in chunks to handle large files efficiently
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
    """
    Stores automated verification data extracted from documents.
    Implements JSONB for flexibility and confidence scoring per SRS 3.4.2.11.
    """
    evidence = models.ForeignKey(
        'DocumentEvidence', 
        on_delete=models.CASCADE, 
        related_name='ocr_results'
    )
    extracted_json = models.JSONField(
        verbose_name="Extracted Fields",
        help_text="Structured data (e.g., Hospital Name, Diagnosis) in JSON format."
    )
    confidence_score = models.DecimalField(
        max_digits=3, 
        decimal_places=2,
        help_text="Accuracy probability (0.00 to 1.00)."
    )
    has_hospital_stamp = models.BooleanField(
        default=False,
        verbose_name="Stamp Detected",
        help_text="Visual flag for physical authentication markers."
    )
    is_fraudulent = models.BooleanField(
        default=False,
        help_text="Triggered if automated patterns detect forgery or tampering."
    )
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "OCR Result"
        verbose_name_plural = "OCR Results"
        ordering = ['-processed_at']

    def __str__(self):
        return f"OCR for Evidence {self.evidence.id} (Score: {self.confidence_score})"


class ProofOfDelivery(models.Model):
    """
    Publicly verifiable proof that funds reached the intended target.
    Linked to the 30-day compliance window defined in SRS Chapter 3.
    """
    campaign = models.ForeignKey(
        'Campaign', 
        on_delete=models.CASCADE, 
        related_name='pods'
    )
    ngo = models.ForeignKey(
        'identity.NGO', 
        on_delete=models.PROTECT, 
        related_name='submitted_pods'
    )
    evidence_url = models.FileField(
        upload_to=C.STORAGE['POD_DIR'],
        help_text="Publicly accessible proof (Receipts, photos, etc.)"
    )
    submission_date = models.DateTimeField(auto_now_add=True)
    report_count = models.PositiveIntegerField(
        default=0,
        help_text="Count of community flags against this PoD."
    )
    is_under_investigation = models.BooleanField(default=False)
    investigated_by = models.ForeignKey(
        'identity.User', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='investigated_pods'
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='uploaded_pods'
    )
    admin_notes = models.TextField(null=True, blank=True)

    class Meta:
        verbose_name = "Proof of Delivery"
        verbose_name_plural = "Proofs of Delivery"

    def __str__(self):
        return f"PoD for Campaign {self.campaign.id} - Flags: {self.report_count}"


class PodReport(models.Model):
    """
    Mechanism for donors and the public to report suspicious Proofs of Delivery.
    Ensures accountability through unique reporting constraints.
    """
    pod = models.ForeignKey(
        'ProofOfDelivery', 
        on_delete=models.CASCADE, 
        related_name='reports'
    )
    user = models.ForeignKey(
        'identity.User', 
        on_delete=models.CASCADE,
        help_text="User submitting the report."
    )
    reason = models.TextField(
        verbose_name="Report Reason",
        help_text="Detailed explanation of why this PoD is being flagged."
    )
    reported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Prevents a single user from spamming multiple reports on the same PoD
        unique_together = ('pod', 'user')

    def __str__(self):
        return f"Report by {self.user.email} on PoD {self.pod.id}"