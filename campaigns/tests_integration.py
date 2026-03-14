import pytest
from unittest.mock import patch
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile
from campaigns.models import Campaign, DocumentEvidence, OCRResult
from core import constants as C
from django.utils import timezone
from datetime import timedelta

# transaction=True የግድ ያስፈልጋል on_commit ታስኮችን ለመፈተሽ
@pytest.mark.django_db(transaction=True)
class TestCampaignIntegration:
    def setup_method(self):
        self.client = APIClient()
        # ለሁሉም ቴስቶች የሚሆን ፐርሚሽን Patch
        self.patchers = [
            patch('identity.permissions.IsLevel2Verified.has_permission', return_value=True),
            patch('identity.permissions.IsIdentityClean.has_permission', return_value=True),
            patch('identity.permissions.IsComplianceActive.has_permission', return_value=True),
            patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True),
            patch('identity.permissions.IsTenantMember.has_permission', return_value=True),
            patch('identity.permissions.IsAccountantOnly.has_permission', return_value=True),
        ]
        for p in self.patchers:
            p.start()

    def teardown_method(self):
        for p in self.patchers:
            p.stop()

    @patch('campaigns.tasks.trigger_ocr_vetting.delay')
    @patch('campaigns.tasks.notify_campaign_status.delay')
    def test_campaign_initiation_integration(self, mock_notify, mock_ocr, test_user, test_ngo, medical_category):
        self.client.force_authenticate(user=test_user)
        url = reverse('campaign-list')
        
        requirement = medical_category.requirements.create(document_name="Medical Report", is_mandatory=True)
        test_file = SimpleUploadedFile("report.jpg", b"fake_content", content_type="image/jpeg")
        
        payload = {
            "title": "Integration Test Campaign",
            "description": "Testing the full lifecycle integration",
            "goal_amount": "10000.00",
            "category": medical_category.pk,
            "ngo": test_ngo.ngo_id,
            "end_date": (timezone.now() + timedelta(days=30)).isoformat(),
            "evidences_requirements": [requirement.pk],
            "evidences_files": [test_file]
        }

        response = self.client.post(url, payload, format='multipart')
        
        assert response.status_code == status.HTTP_201_CREATED
        # Task Trigger Check
        assert mock_ocr.called is True

    def test_ocr_task_logic_integration(self, test_user, test_ngo, medical_category):
        """OCR ታስክ ለምን እንደማይሰራ መመርመሪያ (Debug)"""
        from campaigns.tasks import trigger_ocr_vetting
        import os

        # 1. ዳታ መፍጠር
        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="OCR Task Test", goal_amount=5000, status=C.CAMPAIGN_STATUS['PENDING'],
            end_date=timezone.now() + timedelta(days=30)
        )
        req = medical_category.requirements.create(document_name="Medical Report")
        
        # ትክክለኛ የፋይል Mock እንፍጠር (Path ስህተት እንዳይመጣ)
        test_file = SimpleUploadedFile("test.jpg", b"fake image content", content_type="image/jpeg")
        evidence = DocumentEvidence.objects.create(
            campaign=campaign, requirement=req, file=test_file
        )

        # 2. Mocking
        with patch('pytesseract.image_to_string') as mock_tesseract:
            mock_tesseract.return_value = "this is a hospital medical report for a patient."
            
            # ፋይሉ በሲስተሙ ውስጥ መኖሩን ለማረጋገጥ Mock እናድርገው (Image.open እንዳይከሽፍ)
            with patch('PIL.Image.open') as mock_image:
                # ታስኩን እንጥራውና ውጤቱን እንያዝ
                result = trigger_ocr_vetting(evidence.id)
                
                # የታስኩን የሪተርን መልእክት እናትም
                print(f"\nTASK RESULT: {result}")
                
                # ውጤቱን እንፈትሽ
                assert "SUCCESS" in result, f"Task failed with message: {result}"
                
                updated_campaign = Campaign.objects.get(id=campaign.id)
                assert updated_campaign.status == C.CAMPAIGN_STATUS['OCR_VERIFIED']

    @patch('identity.services.ComplianceService.unlock_after_pod_submission')
    def test_pod_upload_unlocks_ngo(self, mock_unlock, test_user, test_ngo, medical_category):
        # ዩዘሩን የዛ NGO አባል እናድርገው
        test_user.role = C.ROLES['ACCOUNTANT']
        test_user.ngo = test_ngo
        test_user.save()
        
        self.client.force_authenticate(user=test_user)

        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Completed for PoD", status=C.CAMPAIGN_STATUS['COMPLETED'],
            goal_amount=1000, end_date=timezone.now() + timedelta(days=30)
        )
        
        url = reverse('campaign-upload-pod', kwargs={'pk': campaign.pk})
        test_pod = SimpleUploadedFile("receipt.pdf", b"pdf_content", content_type="application/pdf")
        
        # multipart ፎርማት መጠቀምዎን ያረጋግጡ
        response = self.client.post(url, {"file": test_pod}, format='multipart')
        
        assert response.status_code == status.HTTP_200_OK
        assert mock_unlock.called is True