import os
import logging
import pytesseract
from PIL import Image
from pdf2image import convert_from_path
from celery import shared_task
from django.core.mail import send_mail
from django.conf import settings
from django.db import transaction

from core import constants as C 
from audit.services import AuditService
from .models import DocumentEvidence, OCRResult, Campaign

logger = logging.getLogger(__name__)

@shared_task(name="campaigns.tasks.trigger_ocr_vetting")
def trigger_ocr_vetting(evidence_id):
    """
    Asynchronous task to perform OCR on uploaded evidence.
    Validates document type, checks for fraud, and updates campaign status.
    """
    try:
        # 1. Fetch Data with related fields for efficiency
        evidence = DocumentEvidence.objects.select_related(
            'campaign', 'campaign__user', 'requirement'
        ).get(id=evidence_id)
        
        campaign = evidence.campaign
        requirement = evidence.requirement
        file_path = evidence.file.path
        extracted_text = ""

        # 2. File Processing (Support for PDF and Images)
        file_extension = os.path.splitext(file_path)[1].lower()
        if file_extension == '.pdf':
            # Convert PDF pages to images for Tesseract
            pages = convert_from_path(file_path, 300)
            for page in pages:
                extracted_text += pytesseract.image_to_string(page, lang='amh+eng')
        else:
            with Image.open(file_path) as img:
                extracted_text = pytesseract.image_to_string(img, lang='amh+eng')
        
        clean_text = extracted_text.lower()

        # 3. Hard Rejection (Empty or Unreadable Image)
        if not extracted_text.strip() or len(extracted_text.strip()) < 15:
            return handle_ocr_failure(campaign, "The uploaded image is unreadable or contains no text.")

        # 4. Keyword Validation (Verification of Document Category)
        # These can be moved to constants.py or DB for dynamic updates
        category_keywords = {
            'Medical Report': ['hospital', 'doctor', 'patient', 'clinic', 'ህክምና', 'ሆስፒታል', 'ታካሚ'],
            'ID Card': ['nationality', 'birth', 'ኢትዮጵያዊ', 'ዜግነት', 'መታወቂያ'],
        }
        required_list = category_keywords.get(requirement.document_name, [])
        found_keywords = [kw for kw in required_list if kw in clean_text]

        if required_list and not found_keywords:
            return handle_ocr_failure(
                campaign, 
                f"Document mismatch: The file does not appear to be a '{requirement.document_name}'."
            )

        # 5. Fraud Analysis (Soft Check for Tampering/Templates)
        is_fraud = False
        fraud_keywords = ['sample', 'fake', 'የሙከራ', 'test', 'template', 'void']
        if any(keyword in clean_text for keyword in fraud_keywords):
            is_fraud = True

        # 6. Record OCR Results
        ocr_res, _ = OCRResult.objects.update_or_create(
            evidence=evidence,
            defaults={
                'extracted_json': {
                    "raw_text": extracted_text[:1000], # Storing first 1000 chars for preview
                    "matched_keywords": found_keywords
                }, 
                'confidence_score': 0.40 if is_fraud else 0.95,
                'is_fraudulent': is_fraud
            }
        )

        # 7. Risk Alert Generation (Audit Service Integration)
        if is_fraud:
            AuditService.create_risk_alert(
                campaign=campaign,
                alert_type="OCR_FRAUD_DETECTION",
                risk_level="HIGH",
                ocr_result=ocr_res,
                description=f"Suspicious terms detected in document. Keywords: {found_keywords}"
            )
        
        # 8. Automated Status Assignment
        campaign.is_high_risk = is_fraud
        if is_fraud:
            # If suspicious, move to manual review queue
            campaign.status = C.CAMPAIGN_STATUS['PENDING_MANUAL']
        else:
            # If clean, move to verified state for final approval
            campaign.status = C.CAMPAIGN_STATUS['OCR_VERIFIED']

        campaign.save(update_fields=['is_high_risk', 'status'])
        return f"SUCCESS: OCR processed for Campaign {campaign.id}. New status: {campaign.status}"

    except DocumentEvidence.DoesNotExist:
        logger.error(f"OCR Task failed: Evidence {evidence_id} not found.")
    except Exception as e:
        logger.error(f"FATAL OCR ERROR: {str(e)}")
        return f"ERROR: {str(e)}"

def handle_ocr_failure(campaign, reason_message):
    """Internal helper to reject campaigns failing automated checks."""
    campaign.status = C.CAMPAIGN_STATUS['REJECTED'] 
    campaign.rejection_reason = f"Automated Verification Failed: {reason_message}"
    campaign.save(update_fields=['status', 'rejection_reason'])
    
    # Notify User via email
    notify_campaign_status.delay(campaign.id, 'REJECTED')
    return f"REJECTED: {reason_message}"

@shared_task(name="campaigns.tasks.notify_campaign_status")
def notify_campaign_status(campaign_id, status_type):
    """Sends localized email notifications to campaign owners based on status changes."""
    try:
        campaign = Campaign.objects.select_related('user').get(id=campaign_id)
        user = campaign.user
        
        subjects = {
            'CREATED': f"Campaign Registered: '{campaign.title}'",
            'LIVE': f"Congratulations! '{campaign.title}' is now LIVE",
            'REJECTED': f"Update regarding your campaign submission",
            'LOCKED': "Security Alert: Campaign Locked"
        }
        
        subject = subjects.get(status_type, "EthioTrust Update")
        message = f"Hello {user.full_name},\n\nYour campaign is currently in '{campaign.get_status_display()}' status."
        
        if status_type == 'REJECTED' and campaign.rejection_reason:
            message += f"\nReason: {campaign.rejection_reason}"

        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email])
        return f"Notification sent to {user.email}"
    except Exception as e:
        logger.error(f"Email Error: {str(e)}")