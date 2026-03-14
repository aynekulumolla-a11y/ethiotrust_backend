import pytest
from django.utils import timezone
from unittest.mock import patch, MagicMock
from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from core.exceptions import ComplianceError, EthioTrustException,PermissionDeniedError, ComplianceError
from identity.models import User, NGO
from campaigns.models import Campaign, CampaignCategory, CategoryRequirement, DocumentEvidence
from campaigns.services import CampaignLifecycleService, CampaignApprovalService
from core import constants as C
from campaigns.validators import (
    validate_campaign_goal, 
    validate_campaign_end_date, 
    validate_file_security,
    validate_report_reason
)

class TestCampaignValidatorsUnit:
    
    # 1. የገንዘብ መጠን ፍተሻ
    def test_validate_campaign_goal_success(self):
        # 500 ብር ትክክል ስለሆነ ምንም ስህተት መፈጠር የለበትም
        validate_campaign_goal(500)

    def test_validate_campaign_goal_fails(self):
        # 0 ወይም ከዜሮ በታች ሲሆን ComplianceError መወርወር አለበት
        with pytest.raises(ComplianceError) as exc:
            validate_campaign_goal(0)
        assert exc.value.code == "INVALID_GOAL_AMOUNT"

    # 2. የቀን ፍተሻ
    def test_validate_campaign_end_date_success(self):
        # ከዛሬ 10 ቀን በኋላ ያለ ቀን ትክክል ነው
        future_date = timezone.now() + timedelta(days=10)
        validate_campaign_end_date(future_date)

    def test_validate_campaign_end_date_fails(self):
        # ያለፈ ቀን ሲሰጥ ComplianceError መወርወር አለበት
        past_date = timezone.now() - timedelta(days=1)
        with pytest.raises(ComplianceError) as exc:
            validate_campaign_end_date(past_date)
        assert exc.value.code == "INVALID_END_DATE"

    # 3. የፋይል ደህንነት ፍተሻ (Security)
    def test_validate_file_security_invalid_extension(self):
        # .txt ያልተፈቀደ ፋይል ነው (በ constants.py መሰረት)
        bad_file = SimpleUploadedFile("test.txt", b"some content")
        with pytest.raises(EthioTrustException) as exc:
            validate_file_security(bad_file)
        assert "ያልተፈቀደ የፋይል አይነት" in str(exc.value.detail)

    def test_validate_file_security_too_large(self):
        # በጣም ትልቅ ፋይል (ከ MAX_SIZE_MB በላይ)
        # ለቴስት እንዲመቸን 11MB ፋይል እንፍጠር (constants ላይ 10 ከሆነ)
        large_content = b"0" * (11 * 1024 * 1024) 
        large_file = SimpleUploadedFile("big.jpg", large_content, content_type="image/jpeg")
        
        with pytest.raises(EthioTrustException) as exc:
            validate_file_security(large_file)
        assert exc.value.code == "FILE_TOO_LARGE"

    # 4. የሪፖርት ምክንያት ፍተሻ
    def test_validate_report_reason_too_short(self):
        # ከ 10 ፊደል በታች ሲሆን
        with pytest.raises(EthioTrustException) as exc:
            validate_report_reason("አጭር")
        assert exc.value.code == "REPORT_TOO_SHORT"
@pytest.mark.django_db
class TestCampaignModelsUnit:

    # 1. Campaign Model Test
    def test_campaign_creation_defaults(self, test_user, test_ngo, medical_category):
        """ካምፔይን ሲፈጠር Default Status 'PENDING' መሆኑን ማረጋገጥ"""
        campaign = Campaign.objects.create(
            user=test_user,
            ngo=test_ngo,
            category=medical_category,
            title="Help for Heart Surgery",
            goal_amount=50000,
            end_date=timezone.now() + timedelta(days=30)
        )
        assert str(campaign) == "Help for Heart Surgery"
        assert campaign.status == C.CAMPAIGN_STATUS['PENDING']
        assert campaign.current_balance == 0.00
        assert campaign.is_high_risk is False

    # 2. DocumentEvidence Hash Logic Test (ይህ በጣም ወሳኝ ነው)
    def test_document_evidence_auto_fields(self, test_user, test_ngo, medical_category):
        """DocumentEvidence ሲቀመጥ Hash እና File Type በራሱ መፈጠሩን ማረጋገጥ"""
        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Test", goal_amount=100, end_date=timezone.now() + timedelta(days=1)
        )
        req = CategoryRequirement.objects.create(category=medical_category, document_name="ID")
        
        test_file = SimpleUploadedFile("my_doc.pdf", b"fake-pdf-content", content_type="application/pdf")
        evidence = DocumentEvidence.objects.create(
            campaign=campaign,
            requirement=req,
            file=test_file
        )

        assert evidence.file_hash is not None
        assert len(evidence.file_hash) == 64  # SHA-256 length
        assert evidence.file_type == "PDF"

    # 3. Category Unique Constraint Test
    def test_category_unique_name(self):
        """ተመሳሳይ ስም ያለው ካቴጎሪ መፍጠር አለመቻሉን ማረጋገጥ"""
        from django.db import IntegrityError
        CampaignCategory.objects.create(name="Education")
        with pytest.raises(IntegrityError):
            CampaignCategory.objects.create(name="Education")

    # 4. ProofOfDelivery Accountant Constraint Logic
    def test_pod_str(self, test_user, test_ngo, medical_category):
        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Campaign PoD", goal_amount=100, end_date=timezone.now() + timedelta(days=1)
        )
        from campaigns.models import ProofOfDelivery
        pod = ProofOfDelivery.objects.create(
            campaign=campaign,
            ngo=test_ngo,
            evidence_url=SimpleUploadedFile("pod.jpg", b"content")
        )
        assert f"PoD for {campaign.id}" in str(pod)
@pytest.mark.django_db
class TestCampaignServicesUnit:

    # --- 1. CampaignLifecycleService Tests ---

    @patch('campaigns.tasks.trigger_ocr_vetting.delay')
    @patch('campaigns.tasks.notify_campaign_status.delay')
    def test_initiate_campaign_logic(self, mock_notify, mock_ocr, test_user, test_ngo, medical_category):
        campaign_data = {
            'title': 'Test Service Campaign',
            'goal_amount': 10000,
            'ngo': test_ngo,
            'category': medical_category,
            'end_date': timezone.now() + timezone.timedelta(days=30)
        }
        
        requirement = medical_category.requirements.create(document_name="Test Doc")
        # ከ MagicMock ይልቅ SimpleUploadedFile እንጠቀም
        test_file = SimpleUploadedFile("test.jpg", b"file_content", content_type="image/jpeg")
        evidences_data = [{'requirement': requirement, 'file': test_file}]

        campaign = CampaignLifecycleService.initiate_campaign(test_user, campaign_data, evidences_data)

        assert campaign.title == 'Test Service Campaign'
        assert Campaign.objects.filter(id=campaign.id).exists()

    def test_approve_campaign_tenant_isolation_fails(self, test_user, test_ngo, medical_category):
        """የሌላ NGO ሰራተኛ የሌላን ድርጅት ካምፔይን ማጽደቅ አለመቻሉን (Security) ያረጋግጣል።"""
        # 1. ካምፔይን መፍጠር
        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Isolated Campaign", goal_amount=1000, 
            status=C.CAMPAIGN_STATUS['OCR_VERIFIED'],
            end_date=timezone.now() + timezone.timedelta(days=5)
        )

        # 2. የሌላ NGO ሰራተኛ መፍጠር
        from identity.models import User, NGO
        other_user = User.objects.create_user(email="intruder@ngo2.com", password="pass")
        other_ngo = NGO.objects.create(ngo_name="NGO 2", license_number="L2", admin_user=other_user)
        other_user.ngo = other_ngo
        other_user.save()

        # 3. ማጽደቅ ሲሞክር መከልከሉን ማረጋገጥ
        with pytest.raises(PermissionDeniedError) as exc:
            CampaignApprovalService.approve_campaign(campaign.id, other_user)
        assert exc.value.code == "tenant_isolation_breach"

    def test_claim_campaign_already_assigned(self, test_user, test_ngo, medical_category):
        """አንድ ካምፔይን በሌላ ሰው ከተያዘ (Claim) ዳግም መያዝ አለመቻሉን ያረጋግጣል።"""
        staff1 = test_user # NGO Admin
        staff2 = User.objects.create_user(email="staff2@ngo.com", password="pass")
        
        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Claim Test", goal_amount=1000, 
            status=C.CAMPAIGN_STATUS['PENDING'],
            assigned_to=staff1, # ቀድሞ ለ staff1 ተሰጥቷል
            end_date=timezone.now() + timezone.timedelta(days=5)
        )

        with pytest.raises(ComplianceError):
            CampaignApprovalService.claim_campaign(campaign.id, staff2)

    @patch('campaigns.tasks.notify_campaign_status.delay')
    def test_reject_campaign_logic(self, mock_notify, test_user, test_ngo, medical_category):
        """ካምፔይን ውድቅ ሲደረግ ስታተሱ መቀየሩን እና ምክንያቱ መመዝገቡን ያረጋግጣል።"""
        
        # 1. መጀመሪያ ሰራተኛውን ከ NGOው ጋር እናያይዘው (ይህ ነው የጎደለው)
        test_user.ngo = test_ngo
        test_user.save()
        
        campaign = Campaign.objects.create(
            user=test_user, 
            ngo=test_ngo, 
            category=medical_category,
            title="To Be Rejected", 
            goal_amount=1000,
            status=C.CAMPAIGN_STATUS['PENDING'],
            end_date=timezone.now() + timezone.timedelta(days=5)
        )

        reason = "ሰነዱ ግልጽ አይደለም"
        # አሁን test_user የዚህ NGO አባል ስለሆነ Access Denied አይመጣም
        CampaignApprovalService.reject_campaign(campaign.id, test_user, reason)

        campaign.refresh_from_db()
        assert campaign.status == 'REJECTED'
        assert campaign.rejection_reason == reason
        assert campaign.reviewed_by == test_user