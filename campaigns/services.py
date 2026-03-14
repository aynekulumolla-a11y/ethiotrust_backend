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
from campaigns.tasks import trigger_ocr_vetting, notify_campaign_status
from datetime import timedelta
from audit.services import AuditService



logger = logging.getLogger(__name__)

class CampaignLifecycleService:
    """
    SRS Section 2.3.2, 3.6 & 4.2: 
    የካምፔይንን ጅማሬ፣ ማስረጃዎችን እና የህግ ተገዢነትን (Compliance) በአንድ ላይ የሚመራ።
    """

    @staticmethod
    @transaction.atomic
    def initiate_campaign(user, campaign_data, evidences_data):
        """
        አዲስ ካምፔይን ይፈጥራል፣ ሰነዶችን ይመዘግባል፣ ከዚያም OCR እና ኢሜይል ታስኮችን ይቀሰቅሳል።
        """
        # 1. ካምፔይን ዳታ ውስጥ 'evidences' ካለ እናጸዳዋለን (በሞዴሉ ውስጥ ስለሌለ)
        campaign_data.pop('evidences', None)
        
        # 2. Campaign Object Creation
        # መጀመሪያ ስታተሱ PENDING ሆኖ ይፈጠራል
        campaign = Campaign.objects.create(
            user=user,
            status=C.CAMPAIGN_STATUS['PENDING'],
            current_balance=0.00,
            **campaign_data
        )
        transaction.on_commit(
            lambda: AuditService.log_action(
                actor=user,
                action_type="CAMPAIGN_CREATE",
                table_name="CAMPAIGN",
                target_id=campaign.id,
                new_val={
                    "title": campaign.title, 
                    "goal": str(campaign.goal_amount),
                    "category": campaign.category.name
                }
            )
        )

        # 3. Evidence Processing [SRS 2.4.1.4]
        for ev in evidences_data:
            evidence = DocumentEvidence.objects.create(
                campaign=campaign,
                requirement=ev['requirement'],
                file=ev['file']
            )

            # ጠቃሚ፡ OCR ታስኩ የሚቀሰቀሰው ዳታቤዙ ሴቭ ማድረጉን ሲያረጋግጥ ብቻ ነው (on_commit)
            # ይህ 'Race Condition' እንዳይፈጠር ይከላከላል
            transaction.on_commit(
                lambda evidence_id=evidence.id: trigger_ocr_vetting.delay(evidence_id)
            )

        # 4. ተጠቃሚው ካምፔይን መፍጠሩን የሚያውቅበት ኢሜይል
        transaction.on_commit(
            lambda: notify_campaign_status.delay(campaign.id, 'CREATED')
        )
        
        logger.info(f"Campaign {campaign.id} initiated by {user.email} with {len(evidences_data)} evidences.")
        return campaign
    @staticmethod
    @transaction.atomic
    def handle_pod_upload(campaign, accountant_user, pod_file):
        """
        SRS 3.4.2.7: PoD ፋይል መቀበያ እና የ Identity Service ትስስር።
        """
        # 1. Permission Guard
        if accountant_user.role != C.ROLES['ACCOUNTANT']:
            raise PermissionDeniedError("PoD የመጫን ስልጣን የ Accountant ብቻ ነው።")

        # 2. ፋይሉን መመዝገብ (ፊልዶቹ ከሞዴሉ ጋር እንዲገጥሙ ተደርጓል)
        pod_record = ProofOfDelivery.objects.create(
            campaign=campaign,
            ngo=campaign.ngo,           # ሞዴሉ ngo ስለሚፈልግ መጨመር አለበት
            evidence_url=pod_file,      # 'document' የነበረው ወደ 'evidence_url' ተቀይሯል
            uploaded_by=accountant_user
        )

        # 3. የካምፔይኑን ዳታ ማዘመን
        campaign.pod_submitted = True
        campaign.save(update_fields=['pod_submitted'])

        # 4. Identity Service Call
        from identity.services import ComplianceService
        unlocked = ComplianceService.unlock_after_pod_submission(campaign.ngo)

        logger.info(f"PoD uploaded for Campaign {campaign.pk}. Identity Unlock: {unlocked}")
        return pod_record
    

class CampaignApprovalService:
    """
    SRS Section 3.3 & 3.4.2.3: NGO Staff Approval Logic.
    ይህ ሰርቪስ በ OCR ያለፉ ካምፔይኖችን ወደ LIVE (ልገሳ መቀበያ) ደረጃ ያሸጋግራል።
    """

    @staticmethod
    @transaction.atomic
    def claim_campaign(campaign_id, staff_user):
        """
        ካምፔይንን ለመገምገም መያዝ (Claim)።
        የሰራተኛ ካምፔይን ከሆነ መገምገም የሚችለው NGO Admin ብቻ ነው።
        """
        campaign = Campaign.objects.select_for_update().get(id=campaign_id)
        
        # 1. ራሱ የፈጠረውን ራሱ እንዳይነካ (Self-Approval Guard)
        if campaign.user == staff_user:
            raise PermissionDeniedError("የራስዎን ካምፔይን ማጽደቅ አይችሉም።")

        # 2. የሰራተኛ ካምፔይን ከሆነ ሪቪውየሩ NGO_ADMIN መሆኑን ማረጋገጥ
        # የካምፔይኑ ፈጣሪ (campaign.user) ሰራተኛ (Staff) ከሆነ፡
        creator_is_staff = campaign.user.role in [C.ROLES['REVIEWER'], C.ROLES['ACCOUNTANT'], C.ROLES['NGO_ADMIN']]
        
        if creator_is_staff and staff_user.role != C.ROLES['NGO_ADMIN']:
            raise PermissionDeniedError(
                "ይህ ካምፔይን በባልደረባዎ የቀረበ ስለሆነ፣ ማጽደቅ የሚችለው የድርጅቱ Admin ብቻ ነው።"
            )

        # 3. Tenant Isolation Check
        if not staff_user.is_superuser and campaign.ngo != getattr(staff_user, 'ngo', None):
             raise PermissionDeniedError("የሌላ ድርጅት ካምፔይን የመነካት ስልጣን የለዎትም።")

        # 4. መደበኛ የሁኔታ ቼኮች (Guard Clauses)
        if campaign.assigned_to and campaign.assigned_to != staff_user:
            raise ComplianceError(f"ይህ ካምፔይን በ {campaign.assigned_to.email} ተይዟል።")

        if campaign.status in [C.CAMPAIGN_STATUS['LIVE'], 'REJECTED']:
             raise ComplianceError("ይህ ካምፔይን ውሳኔ ስላገኘ 'Claim' ማድረግ አይቻልም።")

        # 5. Action
        campaign.assigned_to = staff_user
        campaign.review_started_at = timezone.now()
        campaign.save()
        
        logger.info(f"Campaign {campaign_id} claimed by {staff_user.email}")
        return campaign
    @staticmethod
    @transaction.atomic
    def approve_campaign(campaign_id, staff_user):
        """
        ካምፔይኑን ያጸድቃል፣ ወደ LIVE ይለውጣል፣ እና ልገሳ መቀበል እንዲጀምር ያደርጋል።
        """
        try:
            # select_for_update() በመጠቀም ዳታቤዙ ላይ ሎክ (Lock) እናደርጋለን
            campaign = Campaign.objects.select_for_update().select_related('ngo', 'user').get(id=campaign_id)
        except Campaign.DoesNotExist:
            return None

        # 1. Tenant Isolation Check (ደህንነት)
        if not staff_user.is_superuser:
            user_ngo = getattr(staff_user, 'ngo', None)
            if campaign.ngo != user_ngo:
                logger.warning(f"Unauthorized access attempt by User {staff_user.pk} on Campaign {campaign_id}")
                raise PermissionDeniedError(
                    detail="የሌላ ድርጅት ካምፔይን የማጽደቅ ስልጣን የለዎትም።",
                    code="tenant_isolation_breach"
                )

        # 2. Status Guard (ሁኔታውን ማረጋገጥ)
        # OCR_VERIFIED ወይም PENDING_MANUAL ካልሆነ መፅደቅ አይችልም
        valid_statuses = [C.CAMPAIGN_STATUS['OCR_VERIFIED'], C.CAMPAIGN_STATUS['PENDING_MANUAL']]
        
        if campaign.status not in valid_statuses:
             raise ComplianceError(
                detail=f"ይህ ካምፔይን ባለበት ሁኔታ ({campaign.status}) ማጽደቅ አይቻልም።",
                code="invalid_approval_state"
            )

        # 3. Approve Action
        campaign.status = C.CAMPAIGN_STATUS['LIVE']
        campaign.approved_by = staff_user
        campaign.approved_at = timezone.now()
        campaign.rejection_reason = None # የነበረ ካለ እንዲጠፋ
        campaign.save()

      # ... (ከላይ ያለው የ Guard clauses እና Save ኮድ እንዳለ ሆኖ) ...

        # 3. Approve Action
        campaign.status = C.CAMPAIGN_STATUS['LIVE']
        campaign.approved_by = staff_user
        campaign.approved_at = timezone.now()
        campaign.rejection_reason = None 
        campaign.save()

        # --- እዚህ ጋር ነው ኦዲቱ የሚገባው ---
        from audit.services import AuditService 

        transaction.on_commit(lambda: (
            # 1. ለውስጥ ቁጥጥር (Audit Log)
            AuditService.log_action(
                actor=staff_user,
                action_type="CAMPAIGN_APPROVE",
                table_name="CAMPAIGN",
                target_id=campaign.id,
                new_val={"status": "LIVE", "approved_by": staff_user.email}
            ),
            # 2. ለለጋሾች ግልጽነት (Transparency Timeline)
            AuditService.add_to_timeline(
                campaign=campaign,
                event_type="APPROVED",
                description="ካምፔይኑ በNGOው ተገምግሞ ጸድቋል። አሁን ልገሳ መቀበል ይችላል።"
            ),
            # 3. የኢሜይል ማሳወቂያ
            notify_campaign_status.delay(campaign.id, 'LIVE')
        ))
        # --------------------------------

        logger.info(f"Campaign {campaign.id} approved by {staff_user.email}. Status: LIVE")
        return campaign
   
    @staticmethod
    @transaction.atomic
    def reject_campaign(campaign_id, staff_user, reason):
        """
        ካምፔይኑን ውድቅ ያደርጋል (ለምሳሌ ሰነዱ አጠራጣሪ ከሆነ)።
        """
        try:
            # select_for_update() በመጠቀም ዳታቤዙ ላይ ሎክ (Lock) እናደርጋለን
            # select_related('user') ለኢሜይል ታስኩ ዳታ እንዲያዘጋጅ ይረዳዋል
            campaign = Campaign.objects.select_for_update().select_related('user').get(id=campaign_id)
        except Campaign.DoesNotExist:
            return None

        # 1. Tenant Isolation Check (ደህንነት)
        if not staff_user.is_superuser:
            user_ngo = getattr(staff_user, 'ngo', None)
            if campaign.ngo != user_ngo:
                logger.warning(f"Unauthorized reject attempt by User {staff_user.pk} on Campaign {campaign_id}")
                raise PermissionDeniedError(detail="Access Denied.")

        # 2. Reject Action
        # C.CAMPAIGN_STATUS['REJECTED'] ካለህ እሱን ተጠቀም፣ ካልሆነ 'REJECTED' ይቆይ
        campaign.status = 'REJECTED' 
        campaign.rejection_reason = reason # ለተጠቃሚው የሚላክ ምክንያት
        campaign.reviewed_by = staff_user # ማን እንደገመገመው መመዝገብ (Audit Trail)
        campaign.save()

        # 3. ለተጠቃሚው የውድቅ ምክንያት ኢሜይል መላክ
        transaction.on_commit(
            lambda: notify_campaign_status.delay(campaign.id, 'REJECTED')
        )

        logger.info(f"Campaign {campaign.id} rejected by {staff_user.email}. Reason: {reason}")
        return campaign

   