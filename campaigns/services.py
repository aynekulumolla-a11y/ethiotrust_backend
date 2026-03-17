import logging
from django.db import transaction
from core import constants as C
from core.exceptions import PermissionDeniedError
from .models import Campaign, DocumentEvidence, ProofOfDelivery
from campaigns.tasks import trigger_ocr_vetting, notify_campaign_status
from audit.services import AuditService

logger = logging.getLogger(__name__)

class CampaignLifecycleService:
    """
    SRS Section 2.3.2, 3.6 & 4.2: 
    Orchestrates campaign initiation, evidence management, and compliance workflows.
    """

    @staticmethod
    @transaction.atomic
    def initiate_campaign(user, campaign_data, evidences_data):
        """
        Creates a new campaign, registers documents, and triggers background OCR vetting.
        Ensures all actions are logged in the Audit Trail.
        """
        # 1. Clean data: Remove nested evidence data as it's not a direct Campaign field
        campaign_data.pop('evidences', None)
        
        # 2. Initialize Campaign with PENDING status
        campaign = Campaign.objects.create(
            user=user,
            status=C.CAMPAIGN_STATUS['PENDING'],
            current_balance=0.00,
            **campaign_data
        )

        # 3. Audit Logging: Triggers only after DB commit succeeds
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

        # 4. Evidence Processing [SRS 2.4.1.4]
        for ev in evidences_data:
            evidence = DocumentEvidence.objects.create(
                campaign=campaign,
                requirement=ev['requirement'],
                file=ev['file']
            )

            # CRITICAL: Trigger OCR Task only after successful transaction commit
            # This prevents Celery workers from accessing records that don't exist yet.
            transaction.on_commit(
                lambda evidence_id=evidence.id: trigger_ocr_vetting.delay(evidence_id)
            )

        # 5. Send Status Notification (Background Job)
        transaction.on_commit(
            lambda: notify_campaign_status.delay(campaign.id, 'CREATED')
        )
        
        logger.info(f"Campaign {campaign.id} initiated by {user.email} with {len(evidences_data)} documents.")
        return campaign

    @staticmethod
    @transaction.atomic
    def handle_pod_upload(campaign, accountant_user, pod_file):
        """
        SRS 3.4.2.7: Manages Proof of Delivery (PoD) uploads and triggers NGO compliance unlocking.
        """
        # 1. Authorization Guard
        if accountant_user.role != C.ROLES['ACCOUNTANT']:
            raise PermissionDeniedError("Only users with the 'Accountant' role can upload PoD files.")

        # 2. Register PoD record
        pod_record = ProofOfDelivery.objects.create(
            campaign=campaign,
            ngo=campaign.ngo,
            evidence_url=pod_file,
            uploaded_by=accountant_user
        )

        # 3. Update Campaign status tracking
        campaign.pod_submitted = True
        campaign.save(update_fields=['pod_submitted'])

        # 4. Trigger Identity Compliance: Release potential locks on the NGO
        # Importing locally to avoid circular dependencies
        from identity.services import ComplianceService
        unlocked = ComplianceService.unlock_after_pod_submission(campaign.ngo)

        logger.info(f"PoD uploaded for Campaign {campaign.pk}. NGO Auto-Unlock status: {unlocked}")
        return pod_record
import logging
from django.db import transaction
from django.utils import timezone
from core import constants as C
from core.exceptions import ComplianceError, PermissionDeniedError
from .models import Campaign
from audit.services import AuditService
from campaigns.tasks import notify_campaign_status

logger = logging.getLogger(__name__)

class CampaignApprovalService:
    """
    SRS Section 3.3 & 3.4.2.3: NGO Staff Approval Logic.
    Manages the lifecycle of a campaign from review assignment (Claim) to final decision.
    """

    @staticmethod
    @transaction.atomic
    def claim_campaign(campaign_id, staff_user):
        """
        Assigns a campaign to a specific reviewer.
        Implements self-approval prevention and staff-hierarchy enforcement.
        """
        campaign = Campaign.objects.select_for_update().get(id=campaign_id)
        
        # 1. Self-Approval Guard: A user cannot review their own campaign
        if campaign.user == staff_user:
            raise PermissionDeniedError("You cannot review or approve your own campaign submission.")

        # 2. Staff Hierarchy Guard: If a staff member created the campaign, only an NGO_ADMIN can approve it
        creator_is_staff = campaign.user.role in [C.ROLES['REVIEWER'], C.ROLES['ACCOUNTANT'], C.ROLES['NGO_ADMIN']]
        
        if creator_is_staff and staff_user.role != C.ROLES['NGO_ADMIN']:
            raise PermissionDeniedError(
                "This campaign was submitted by a staff member and requires NGO Admin approval."
            )

        # 3. Tenant Isolation Check
        if not staff_user.is_superuser and campaign.ngo != getattr(staff_user, 'ngo', None):
             raise PermissionDeniedError("Tenant Breach: You cannot access campaigns belonging to another NGO.")

        # 4. Status and Assignment Guards
        if campaign.assigned_to and campaign.assigned_to != staff_user:
            raise ComplianceError(f"This campaign is already being reviewed by {campaign.assigned_to.email}.")

        if campaign.status in [C.CAMPAIGN_STATUS['LIVE'], C.CAMPAIGN_STATUS['REJECTED']]:
             raise ComplianceError("This campaign has already reached a final state and cannot be claimed.")

        # 5. Execute Claim
        campaign.assigned_to = staff_user
        campaign.review_started_at = timezone.now()
        campaign.save()
        
        logger.info(f"Campaign {campaign_id} successfully claimed by {staff_user.email}")
        return campaign

    @staticmethod
    @transaction.atomic
    def approve_campaign(campaign_id, staff_user):
        """
        Transition a campaign to 'LIVE' status, enabling public donations.
        Triggers audit logs, public timeline events, and user notifications.
        """
        campaign = Campaign.objects.select_for_update().select_related('ngo', 'user').get(id=campaign_id)

        # 1. Tenant Isolation
        if not staff_user.is_superuser and campaign.ngo != getattr(staff_user, 'ngo', None):
            raise PermissionDeniedError("Access Denied: NGO mismatch.")

        # 2. Status Validation: Only OCR verified or manually escalated campaigns can be approved
        valid_statuses = [C.CAMPAIGN_STATUS['OCR_VERIFIED'], C.CAMPAIGN_STATUS['PENDING_MANUAL']]
        if campaign.status not in valid_statuses:
             raise ComplianceError(f"Campaign in state '{campaign.status}' cannot be approved.")

        # 3. Finalize Approval
        campaign.status = C.CAMPAIGN_STATUS['LIVE']
        campaign.approved_by = staff_user
        campaign.approved_at = timezone.now()
        campaign.rejection_reason = None 
        campaign.save()

        # 4. Post-Commit Actions (Auditing & Notifications)
        transaction.on_commit(lambda: (
            AuditService.log_action(
                actor=staff_user,
                action_type="CAMPAIGN_APPROVE",
                table_name="CAMPAIGN",
                target_id=campaign.id,
                new_val={"status": "LIVE", "approved_by": staff_user.email}
            ),
            AuditService.add_to_timeline(
                campaign=campaign,
                event_type="APPROVED",
                description="Campaign reviewed and approved by the NGO. Now accepting donations."
            ),
            notify_campaign_status.delay(campaign.id, 'LIVE')
        ))

        logger.info(f"Campaign {campaign.id} approved by {staff_user.email}")
        return campaign
   
    @staticmethod
    @transaction.atomic
    def reject_campaign(campaign_id, staff_user, reason):
        """
        Marks a campaign as rejected, requiring a mandatory explanation.
        """
        campaign = Campaign.objects.select_for_update().select_related('user').get(id=campaign_id)

        # 1. Tenant Isolation
        if not staff_user.is_superuser and campaign.ngo != getattr(staff_user, 'ngo', None):
            raise PermissionDeniedError("Access Denied.")

        # 2. Execute Rejection
        campaign.status = C.CAMPAIGN_STATUS['REJECTED']
        campaign.rejection_reason = reason 
        campaign.reviewed_by = staff_user 
        campaign.save()

        # 3. Notify User
        transaction.on_commit(
            lambda: notify_campaign_status.delay(campaign.id, 'REJECTED')
        )

        logger.info(f"Campaign {campaign.id} rejected by {staff_user.email}. Reason: {reason}")
        return campaign