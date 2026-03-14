import pytesseract
from PIL import Image
from celery import shared_task
from django.core.mail import send_mail
from django.conf import settings
from core import constants as C 
from .models import DocumentEvidence, OCRResult, Campaign
from pdf2image import convert_from_path
from audit.services import AuditService
import os

@shared_task(name="campaigns.tasks.trigger_ocr_vetting")
def trigger_ocr_vetting(evidence_id):
    try:
        # 1. ዳታውን ማምጣት
        evidence = DocumentEvidence.objects.select_related(
            'campaign', 'campaign__user', 'requirement'
        ).get(id=evidence_id)
        campaign = evidence.campaign
        requirement = evidence.requirement
        file_path = evidence.file.path
        extracted_text = ""

        # 2. ፋይል ማንበብ (PDF/Image)
        file_extension = os.path.splitext(file_path)[1].lower()
        if file_extension == '.pdf':
            pages = convert_from_path(file_path, 300)
            for page in pages:
                extracted_text += pytesseract.image_to_string(page, lang='amh+eng')
        else:
            with Image.open(file_path) as img:
                extracted_text = pytesseract.image_to_string(img, lang='amh+eng')
        
        clean_text = extracted_text.lower()

        # 3. Hard Rejection (ባዶ ምስል)
        if not extracted_text.strip() or len(extracted_text.strip()) < 15:
            return handle_ocr_failure(campaign, "ምስሉ ሊነበብ የሚችል ጽሁፍ አልያዘም ወይም በጣም ደብዛዛ ነው።")

        # 4. Keyword Validation (የሰነድ አይነት ማረጋገጫ)
        category_keywords = {
            'Medical Report': ['hospital', 'doctor', 'patient', 'clinic', 'ህክምና', 'ሆስፒታል', 'ታካሚ'],
            'ID Card': ['nationality', 'birth', 'ኢትዮጵያዊ', 'ዜግነት', 'መታወቂያ'],
        }
        required_list = category_keywords.get(requirement.document_name, [])
        found_keywords = [kw for kw in required_list if kw in clean_text]

        if required_list and not found_keywords:
            return handle_ocr_failure(
                campaign, 
                f"የሰቀሉት ሰነድ ከሚፈለገው የ'{requirement.document_name}' መረጃ ጋር አይዛመድም።"
            )

        # 5. Fraud Analysis (Soft Check)
        is_fraud = False
        fraud_keywords = ['sample', 'fake', 'የሙከራ', 'test', 'template', 'void']
        if any(keyword in clean_text for keyword in fraud_keywords):
            is_fraud = True

       # 6. ውጤቱን መመዝገብ
        ocr_res, created = OCRResult.objects.update_or_create(
            evidence=evidence,
            defaults={
                'extracted_json': {
                    "raw_text": extracted_text,
                    "matched_keywords": found_keywords
                }, 
                'confidence_score': 0.95 if not is_fraud else 0.40,
                'is_fraudulent': is_fraud
            }
        )

        # 7. አጠራጣሪ ከሆነ ሪስክ አሌርት መፍጠር
        if is_fraud:
            from audit.services import AuditService
            AuditService.create_risk_alert(
                campaign=campaign,
                alert_type="OCR_FRAUD_DETECTION",
                risk_level="HIGH",
                ocr_result=ocr_res,  # እዚህ ጋር ስሙ 'ocr_res' መሆን አለበት
                description=f"በሰነዱ ላይ አጠራጣሪ ቃላት ተገኝተዋል። keywords: {found_keywords}"
            )
        
        # 7. STATUS ASSIGNMENT (ይህ ነው ዋናው ለውጥ)
        campaign.is_high_risk = is_fraud
        
        if is_fraud:
            # ጥርጣሬ ካለ ወደ PENDING_MANUAL (ሰው እንዲያየው)
            campaign.status = C.CAMPAIGN_STATUS['PENDING_MANUAL']
        else:
            # ንጹህ ከሆነ ወደ OCR_VERIFIED (ሰው እንዲያፀድቀው)
            campaign.status = C.CAMPAIGN_STATUS['OCR_VERIFIED']

        campaign.save(update_fields=['is_high_risk', 'status'])

        return f"SUCCESS: Campaign {campaign.id} status set to {campaign.status}"

    except Exception as e:
        return f"FATAL OCR ERROR: {str(e)}"

def handle_ocr_failure(campaign, reason_message):
    """OCR ሲከሽፍ ካምፔይኑን ውድቅ (Reject) የሚያደርግ ረዳት ፈንክሽን"""
    
    # ሁኔታውን ወደ REJECTED እንቀይራለን
    campaign.status = C.CAMPAIGN_STATUS['REJECTED'] 
    # ውድቅ የተደረገበትን ምክንያት በዳታቤዝ እንመዘግባለን (ለታሪክ)
    campaign.rejection_reason = f"OCR Auto-Reject: {reason_message}"
    campaign.save(update_fields=['status', 'rejection_reason'])
    
    # ለተጠቃሚው ኢሜይል መላክ
    send_mail(
        "የካምፔይን ማስረጃ ውድቅ ተደርጓል",
        f"ሰላም {campaign.user.full_name}፣\n\nየሰቀሉት ሰነድ በሲስተማችን ተቀባይነት አላገኘም።\n\nምክንያት፦ {reason_message}\n\nእባክዎ ትክክለኛውን ሰነድ በድጋሚ ይስቀሉ።",
        settings.DEFAULT_FROM_EMAIL,
        [campaign.user.email]
    )
    return f"AUTO-REJECTED: User notified. Reason: {reason_message}"
@shared_task(name="campaigns.tasks.notify_campaign_status")
def notify_campaign_status(campaign_id, status_type):
    """
    ካምፔይን ሁኔታው ሲቀየር ለተጠቃሚው ኢሜይል ይልካል።
    """
    try:
        campaign = Campaign.objects.select_related('user').get(id=campaign_id)
        user = campaign.user
        
        subjects = {
            'CREATED': f"ካምፔይንዎ '{campaign.title}' ተመዝግቧል",
            'LIVE': f"እንኳን ደስ አለዎት! '{campaign.title}' አሁን LIVE ሆኗል",
            'REJECTED': f"ካምፔይንዎ ውድቅ ተደርጓል",
            'LOCKED': "ካምፔይንዎ በደህንነት ምክንያት ታግዷል"
        }
        
        subject = subjects.get(status_type, "EthioTrust Update")
        message = f"ሰላም {user.full_name},\n\nካምፔይንዎ በአሁኑ ሰዓት በ '{campaign.status}' ሁኔታ ላይ ይገኛል።"
        
        if status_type == 'REJECTED':
            message += f"\nምክንያት፡ {campaign.rejection_reason}"

        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email])
        return f"Email sent to {user.email}"
    except Exception as e:
        return f"Email Error: {str(e)}"