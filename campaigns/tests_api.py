import pytest
from unittest.mock import patch
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile
from core import constants as C
from campaigns.models import Campaign, CampaignCategory, CategoryRequirement, ProofOfDelivery
from django.urls import NoReverseMatch


@pytest.mark.django_db
class TestCampaignAPI:
    def setup_method(self):
        self.client = APIClient()
        self.patchers = [
            patch('identity.permissions.IsLevel2Verified.has_permission', return_value=True),
            patch('identity.permissions.IsComplianceActive.has_permission', return_value=True),
            patch('identity.permissions.IsIdentityClean.has_permission', return_value=True),
            patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True),
            patch('identity.permissions.IsTenantMember.has_permission', return_value=True),
            patch('identity.permissions.CanReviewCampaign.has_permission', return_value=True),
            patch('identity.permissions.IsAccountantOnly.has_permission', return_value=True),
        ]
        for p in self.patchers:
            p.start()

    def teardown_method(self):
        for p in self.patchers:
            p.stop()

    def test_campaign_full_lifecycle_api(self, test_user, test_ngo, medical_category):
        self.client.force_authenticate(user=test_user)
        create_url = reverse('campaign-list')
        
        requirement = medical_category.requirements.create(document_name="ID Card", is_mandatory=True)
        test_file = SimpleUploadedFile("id_card.jpg", b"fake_content", content_type="image/jpeg")
        
        data = {
            "title": "API Lifecycle Campaign",
            "description": "Testing full flow",
            "goal_amount": "50000.00",
            "category": medical_category.pk,
            "ngo": test_ngo.ngo_id,
            "end_date": "2026-12-31T00:00:00Z",
            "evidences_requirements": [requirement.pk],
            "evidences_files": [test_file]
        }

        response = self.client.post(create_url, data, format='multipart')
        assert response.status_code == status.HTTP_201_CREATED
        campaign_pk = response.data['id']

        test_user.role = C.ROLES['REVIEWER']
        test_user.ngo = test_ngo
        test_user.save()
        self.client.force_authenticate(user=test_user)

        claim_url = reverse('campaign-claim', kwargs={'pk': campaign_pk})
        res = self.client.post(claim_url)
        assert res.status_code == status.HTTP_200_OK

        campaign = Campaign.objects.get(pk=campaign_pk)
        campaign.status = C.CAMPAIGN_STATUS['OCR_VERIFIED']
        campaign.save()

        approve_url = reverse('campaign-approve', kwargs={'pk': campaign_pk})
        res = self.client.post(approve_url)
        assert res.status_code == status.HTTP_200_OK

    def test_campaign_rejection_api(self, test_user, test_ngo, medical_category):
        test_user.role = C.ROLES['REVIEWER']
        test_user.ngo = test_ngo
        test_user.save()
        self.client.force_authenticate(user=test_user)

        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Reject Me", goal_amount=1000, 
            status=C.CAMPAIGN_STATUS['PENDING'],
            end_date="2026-12-31T00:00:00Z"
        )

        reject_url = reverse('campaign-reject', kwargs={'pk': campaign.pk})
        response = self.client.post(reject_url, data={"reason": ""})
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_accountant_pod_upload_api(self, test_user, test_ngo, medical_category):
        test_user.role = C.ROLES['ACCOUNTANT']
        test_user.ngo = test_ngo
        test_user.save()
        self.client.force_authenticate(user=test_user)

        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Completed Campaign", goal_amount=1000, 
            status=C.CAMPAIGN_STATUS['COMPLETED'],
            end_date="2026-12-31T00:00:00Z"
        )

        pod_url = reverse('campaign-upload-pod', kwargs={'pk': campaign.pk})
        pod_file = SimpleUploadedFile("receipt.pdf", b"pdf_content", content_type="application/pdf")
        
        response = self.client.post(pod_url, {"file": pod_file}, format='multipart')
        assert response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
class TestPublicAndComplianceAPI:
    def setup_method(self):
        self.client = APIClient()

    def test_get_categories_and_requirements(self, medical_category):
        """SRS 3.1.2: ዘርፎችን እና መስፈርቶችን ማግኘት መቻሉን ማረጋገጫ"""
        CategoryRequirement.objects.create(
            category=medical_category,
            document_name="Medical Board License",
            is_mandatory=True
        )
        
        # አንተ ጋር basename='category' ስለሆነ ስሙ 'category-list' ነው
        url = reverse('category-list')
            
        response = self.client.get(url)
        
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) > 0

    def test_report_pod_api(self, test_user, test_ngo, medical_category):
        """SRS 3.4.2.7: በ PoD ላይ ሪፖርት ማድረግ መቻልን ማረጋገጫ"""
        from campaigns.models import Campaign
        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Test Campaign", goal_amount=500, status='COMPLETED',
            end_date="2026-12-31T00:00:00Z"
        )
        pod = ProofOfDelivery.objects.create(
            campaign=campaign, ngo=test_ngo, evidence_url="path/to/file.pdf"
        )

        self.client.force_authenticate(user=test_user)
        # በ urls.py መሰረት basename='compliance' ስለሆነ 
        # report_pod ደግሞ url_path='report-pod' አለው
        url = reverse('compliance-report-pod')
        
        data = {
            "pod": pod.id,
            "reason": "INACCURATE_STORY",
            "description": "The receipt looks fake."
        }
        
        response = self.client.post(url, data)
        assert response.status_code == status.HTTP_201_CREATED

    def test_auto_investigation_trigger(self, test_user, test_ngo, medical_category):
        """የሪፖርት ብዛት 5 ሲሞላ ራስ-ሰር ምርመራ መጀመሩን ማረጋገጫ"""
        from campaigns.models import Campaign
        
        # 1. መጀመሪያ ካምፔይን እና ፖድ መፍጠር (ይህ ዳታ ለቴስቱ ያስፈልጋል)
        campaign = Campaign.objects.create(
            user=test_user, ngo=test_ngo, category=medical_category,
            title="Investigation Campaign", goal_amount=500, status='COMPLETED',
            end_date="2026-12-31T00:00:00Z"
        )
        # ሪፖርቱ 4 የነበረ PoD (5ኛው ሲጨመር እንዲቀሰቀስ)
        pod = ProofOfDelivery.objects.create(
            campaign=campaign, ngo=test_ngo, report_count=4 
        )

        self.client.force_authenticate(user=test_user)
        url = reverse('compliance-report-pod')
        
        # 2. 'reason' ፊልድ ከ 10 ቁምፊ በላይ መሆኑን አረጋግጥ
        long_reason = "This evidence looks suspicious and needs investigation." 
        
        response = self.client.post(url, {
            "pod": pod.id, 
            "reason": long_reason, 
            "description": "Additional details here"
        })
        
        # 3. ሪፖርቱ በስኬት መፈጠሩን ቼክ አድርግ (201 Created)
        assert response.status_code == status.HTTP_201_CREATED
        
        # 4. ዳታቤዙን አድስና ውጤቱን አረጋግጥ
        pod.refresh_from_db()
        assert pod.report_count == 5
        assert pod.is_under_investigation is True