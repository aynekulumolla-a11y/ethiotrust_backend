import logging
import re
from django.db import transaction
from django.utils import timezone
from core import constants as C
from core.exceptions import ComplianceError, IdentityError,PermissionDeniedError, ComplianceError
from .models import Campaign, DocumentEvidence, CampaignCategory, CategoryRequirement, PodReport, ProofOfDelivery
from identity.services import ComplianceService  # ለ Hard-Lock ቼክ
import pytesseract
from PIL import Image
from datetime import timedelta


logger = logging.getLogger(__name__)

class CampaignLifecycleService:
    """
    SRS Section 2.3.2, 3.6 & 4.2: 
    የካምፔይንን ጅማሬ፣ ማስረጃዎችን እና የህግ ተገዢነትን (Compliance) በአንድ ላይ የሚመራ።
    """

    @staticmethod
    @transaction.atomic # ACID Compliance: አንዱ ቢከሽፍ ሁሉም ይመለሳል
    def initiate_campaign(user, campaign_data, evidences_data):
        """
        አዲስ ካምፔይን ይፈጥራል፣ የደህንነት ፍተሻ ያደርጋል፣ እና ማስረጃዎችን ያያይዛል።
        """
        # 1. Identity Guard: Level 2 (Fayda) Verification [FR-3.1]
        if user.trust_level < C.TRUST_LEVELS['VERIFIED']:
            raise IdentityError(
                detail="ካምፔይን ለመጀመር የደረጃ 2 (Fayda) ማረጋገጫ ያስፈልጋል።",
                code=C.ERROR_CODES['UNAUTHORIZED']
            )

        # 2. Institutional Guard: NGO Hard-Lock Check [FR-2.4.2]
        ngo = campaign_data.get('ngo')
        if ngo.is_locked:
            raise ComplianceError(
                detail=f"ድርጅቱ ({ngo.ngo_name}) የ PoD ግዴታውን ባለመወጣቱ የታገደ ስለሆነ አዲስ ካምፔይን መቀበል አይችልም።",
                code=C.ERROR_CODES['FORBIDDEN_LOCKED']
            )

        # 3. Campaign Object Creation
        # ሁኔታው (Status) መጀመሪያ 'PENDING' ይሆናል
        campaign = Campaign.objects.create(
            user=user,
            status=C.CAMPAIGN_STATUS['PENDING'],
            current_balance=0.00,
            **campaign_data
        )

        # 4. Evidence Processing [SRS 2.4.1.4]
        for ev in evidences_data:
            DocumentEvidence.objects.create(
                campaign=campaign,
                requirement=ev['requirement'],
                file=ev['file']
            )
            # እዚህ ጋር ለወደፊቱ trigger_ocr_vetting.delay(evidence.id) መጨመር ይቻላል

        logger.info(f"Campaign '{campaign.title}' created by User {user.user_id} under NGO {ngo.ngo_id}")
        return campaign

    @staticmethod
    @transaction.atomic
    def mark_as_completed(campaign):
        """
        ልገሳው ሲያልቅ (Goal met/Time expired) የሚጠራ። 
        የ 30 ቀን PoD ቆጠራን (idx_pod_deadline) ያስጀምራል።
        """
        campaign.status = C.CAMPAIGN_STATUS['COMPLETED']
        campaign.disbursed_at = timezone.now() # ለ ComplianceService መነሻ
        campaign.save(update_fields=['status', 'disbursed_at'])
        return campaign

    @staticmethod
    @transaction.atomic
    def handle_pod_upload(campaign, accountant_user, pod_file):
        """
        SRS 3.4.2.7: PoD ፋይል መቀበያ እና የ Identity Service ትስስር።
        (ድግግሞሹ ተወግዶ የተስተካከለው ስሪት)
        """
        # 1. Permission Guard
        if accountant_user.role != C.ROLES['ACCOUNTANT']:
            raise PermissionDeniedError("PoD የመጫን ስልጣን የ Accountant ብቻ ነው።")

        # 2. ፋይሉን መመዝገብ
        pod_record = ProofOfDelivery.objects.create(
            campaign=campaign,
            file=pod_file,
            submitted_by=accountant_user
        )

        # 3. የካምፔይኑን ዳታ ማዘመን
        campaign.pod_submitted = True
        campaign.save(update_fields=['pod_submitted'])

        # 4. Identity Service Call (ያለህበትን እገዳ ለመፍታት)
        from identity.services import ComplianceService
        unlocked = ComplianceService.unlock_after_pod_submission(campaign.ngo)

        logger.info(f"PoD uploaded for Campaign {campaign.id}. Identity Unlock: {unlocked}")
        return pod_record
    
class VerificationService:
    """
    SRS Section 3.6.2: Category-Aware Dynamic OCR Processing.
    በ Super Admin የሚገቡ ሪኩዋይርመንቶችን እና ኪዎርዶችን (Keywords) መሰረት አድርጎ ይሰራል።
    """

    @staticmethod
    def process_campaign_evidence(campaign_id):
        # 1. ዳታውን ማምጣት
        try:
            # select_related የምንጠቀመው የዳታቤዝ Query ፍጥነትን ለመጨመር ነው
            campaign = Campaign.objects.select_related('category', 'user').get(id=campaign_id)
        except Campaign.DoesNotExist:
            logger.error(f"Campaign with ID {campaign_id} not found.")
            return None

        evidences = DocumentEvidence.objects.filter(campaign=campaign)
        
        # 2. የካቴጎሪውን ሪኩዋይርመንቶች (Keywords) ከዳታቤዝ ማግኘት
        requirements = CategoryRequirement.objects.filter(category=campaign.category)
        
        all_passed = True
        # ማንኛውም ስም የማይገጥም ከሆነ ለሪቪው ምልክት ይሰጣል
        high_risk_detected = False

        for evidence in evidences:
            try:
                # 3. OCR ስራ: ምስሉን ወደ ጽሁፍ መቀየር
                # አማርኛ እና እንግሊዝኛን ጎን ለጎን ያነባል (lang='amh+eng')
                image = Image.open(evidence.file.path)
                extracted_text = pytesseract.image_to_string(image, lang='amh+eng').lower()
                
                # 4. Keyword Validation (ከዳታቤዝ በሚመጡ ቃላት ማረጋገጥ)
                valid_for_this_doc = False
                for req in requirements:
                    # በኮማ የተለዩ ቃላትን ወደ List መቀየር
                    keywords = [k.strip().lower() for k in (req.ocr_keywords or "").split(',') if k.strip()]
                    
                    # ቢያንስ አንዱ ቁልፍ ቃል በሰነዱ ውስጥ መገኘቱን ማረጋገጥ
                    if any(word in extracted_text for word in keywords):
                        valid_for_this_doc = True
                        break

                if not valid_for_this_doc and requirements.exists():
                    evidence.ocr_status = 'FAILED'
                    evidence.failure_reason = f"ሰነዱ ለ{campaign.category.name} አስፈላጊ የሆኑ ቁልፍ ቃላትን አልያዘም።"
                    all_passed = False
                else:
                    evidence.ocr_status = 'PASSED'
                    evidence.failure_reason = "" # ካለፈ የድሮ ስህተትን ማጽዳት

                # 5. Name Match Check (የስም ማመሳከር ማሻሻያ)
                user_full_name = campaign.user.full_name.lower()
                name_parts = user_full_name.split()
                
                # ቢያንስ አንድ የስሙ ክፍል (ከ 2 ፊደል በላይ የሆነ) በሰነዱ ውስጥ ከሌለ
                if not any(part in extracted_text for part in name_parts if len(part) > 2):
                    high_risk_detected = True
                    # ለ Reviewer እንዲታይ በሰነዱ ላይ ማሳሰቢያ መጻፍ
                    evidence.failure_reason = (evidence.failure_reason or "") + " [ማሳሰቢያ: በሰነዱ ላይ የስም አለመመሳሰል ይታያል]"
                
                evidence.extracted_data = extracted_text
                evidence.save()

            except Exception as e:
                logger.error(f"OCR Processing Error for Evidence {evidence.id}: {str(e)}")
                evidence.ocr_status = 'FAILED'
                evidence.failure_reason = f"OCR Error: {str(e)}"
                all_passed = False
                evidence.save()

        # 6. የካምፔይኑን ስታተስ ማዘመን
        if all_passed:
            campaign.status = C.CAMPAIGN_STATUS['OCR_VERIFIED']
            if high_risk_detected:
                # በሰነዱ ላይ ስም ባይገጥም እንኳ ሙሉ በሙሉ ሪጄክት ከማድረግ ይልቅ ለሪቪው ምልክት ይሰጣል
                campaign.is_high_risk = True 
        else:
            # OCR ካልተሳካ በሰነድህ (5.2.2 Graceful Degradation) መሰረት በእጅ እንዲታይ ይደረጋል
            campaign.status = 'PENDING_MANUAL' 
            
        campaign.save()
        return campaign.status

class CampaignApprovalService:
    """
    SRS Section 3.3 & 3.4.2.3: NGO Staff Approval Logic.
    ይህ ሰርቪስ በ OCR ያለፉ ካምፔይኖችን ወደ LIVE (ልገሳ መቀበያ) ደረጃ ያሸጋግራል።
    """

    @staticmethod
    @transaction.atomic
    def approve_campaign(campaign_id, staff_user):
        """
        ካምፔይኑን ያጸድቃል፣ ወደ LIVE ይለውጣል፣ እና ልገሳ መቀበል እንዲጀምር ያደርጋል።
        """
        try:
            campaign = Campaign.objects.select_related('ngo').get(id=campaign_id)
        except Campaign.DoesNotExist:
            return None

        # 1. Tenant Isolation Check (ደህንነት)
        # ሰራተኛው የራሱ NGO ያልሆነን ካምፔይን የማጽደቅ ስልጣን የለበትም
        if campaign.ngo != staff_user.ngo and not staff_user.is_superuser:
            logger.warning(f"Unauthorized access attempt by User {staff_user.id} on Campaign {campaign_id}")
            raise PermissionDeniedError(
                detail="የሌላ ድርጅት ካምፔይን የማጽደቅ ስልጣን የለዎትም።",
                code="tenant_isolation_breach"
            )

        # 2. Status Guard (ሁኔታውን ማረጋገጥ)
        # ቀድሞውኑ LIVE የሆነን ወይም REJECTED የሆነን ካምፔይን በስህተት እንዳይጸድቅ መከላከል
        valid_statuses = [C.CAMPAIGN_STATUS['OCR_VERIFIED'], 'PENDING_MANUAL']
        if campaign.status not in valid_statuses:
             raise ComplianceError(
                detail=f"ይህ ካምፔይን ባለበት ሁኔታ ({campaign.status}) ማጽደቅ አይቻልም።",
                code="invalid_approval_state"
            )

        # 3. Approve Action
        campaign.status = C.CAMPAIGN_STATUS['LIVE']
        campaign.approved_by = staff_user
        campaign.approved_at = timezone.now()
        
        # ካምፔይኑ LIVE ሲሆን የልገሳ መቀበያ ጊዜው መቆጠር ይጀምራል
        # ለምሳሌ ለ 30 ቀን እንዲቆይ ከፈለግክ፡
        # campaign.end_date = timezone.now() + timedelta(days=30)
        
        campaign.save()

        logger.info(f"Campaign {campaign.id} approved by {staff_user.username}. Status: LIVE")

        # 4. Trigger Notification (ለባለቤቱ "ካምፔይንህ ጸድቋል" የሚል መልዕክት)
        # notify_user_campaign_live.delay(campaign.user.id, campaign.id)

        return campaign

    @staticmethod
    @transaction.atomic
    def reject_campaign(campaign_id, staff_user, reason):
        """
        ካምፔይኑን ውድቅ ያደርጋል (ለምሳሌ ሰነዱ አጠራጣሪ ከሆነ)።
        """
        campaign = Campaign.objects.get(id=campaign_id)

        # Tenant Isolation Check
        if campaign.ngo != staff_user.ngo and not staff_user.is_superuser:
            raise PermissionDeniedError(detail="Access Denied.")

        campaign.status = 'REJECTED'
        campaign.rejection_reason = reason # ለተጠቃሚው የሚላክ ምክንያት
        campaign.approved_by = staff_user
        campaign.save()

        logger.info(f"Campaign {campaign.id} rejected by {staff_user.username}. Reason: {reason}")
        return campaign
    @staticmethod
    @transaction.atomic
    def claim_campaign(campaign_id, staff_user):
        """
        አንድ Reviewer ካምፔይኑን 'የኔ ነው' ብሎ የሚይዝበት (Claim)።
        ይህም ሁለት ሰዎች በአንድ ጊዜ እንዳያጸድቁት ይከላከላል።
        """
        # select_for_update() ዳታቤዙ ላይ Row-level lock ያደርጋል
        campaign = Campaign.objects.select_for_update().get(id=campaign_id)

        # 1. ቀድሞውኑ በሌላ ሰው ከተያዘ መከልከል
        if campaign.assigned_to and campaign.assigned_to != staff_user:
            raise ComplianceError(
                f"ይህ ካምፔይን በ {campaign.assigned_to.username} እየታየ ነው።"
            )

        # 2. ካምፔይኑን ለዚህ ሰራተኛ መመደብ
        campaign.assigned_to = staff_user
        campaign.review_started_at = timezone.now()
        campaign.save()

        logger.info(f"Campaign {campaign_id} claimed by {staff_user.username}")
        return campaign
