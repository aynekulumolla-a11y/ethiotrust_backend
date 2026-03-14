from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import RefreshToken # JWT ለመጠቀም
from audit.models import AuditLog, TransparencyTimeline
from identity.models import NGO
from campaigns.models import Campaign, CampaignCategory
from django.utils import timezone
from datetime import timedelta

User = get_user_model()

class AuditIntegrationTest(APITestCase):
    def setUp(self):
        # 1. ተጠቃሚዎችን መፍጠር
        self.admin_user = User.objects.create_superuser(
            email="admin@ethiotrust.com", 
            password="adminpassword",
            full_name="System Admin",
            mfa_enabled=True,
            is_active=True
        )
        self.normal_user = User.objects.create_user(
            email="donor@gmail.com", 
            password="password123",
            full_name="Normal Donor",
            is_active=True
        )

        # 2. JWT Token ማመንጨት (ለአድሚኑ)
        refresh = RefreshToken.for_user(self.admin_user)
        self.admin_token = str(refresh.access_token)

        # 3. Campaign & Data (ለቴስቱ የሚያስፈልጉ)
        self.category = CampaignCategory.objects.create(name="Emergency")
        self.ngo = NGO.objects.create(ngo_name="Red Cross", admin_user=self.admin_user)
        self.campaign = Campaign.objects.create(
            title="Flood Relief",
            ngo=self.ngo,
            category=self.category,
            user=self.admin_user,
            goal_amount=5000,
            end_date=timezone.now() + timedelta(days=10)
        )
        AuditLog.objects.create(actor=self.admin_user, action_type="LOGIN", affected_table="USER")
        TransparencyTimeline.objects.create(campaign=self.campaign, event_type="INITIAL", description="Test")

    def test_admin_can_view_audit_logs(self):
        """JWT + MFA Session ተጠቅሞ ኦዲት ማየት"""
        # Header ላይ Token መጨመር
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')
        
        # MFA Session ማስመሰል
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        url = reverse('audit-logs-list') 
        response = self.client.get(url)
        
        # 401 ካለ አሁንም ፐርሚሽኑ Header ይፈልጋል ማለት ነው
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_public_can_view_timeline(self):
        url = reverse('timeline-list')
        # ምንም Authentication ሳይኖር
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_unauthorized_access_to_risk_alerts(self):
        # በኖርማል ዩዘር ቶክን መግባት
        refresh = RefreshToken.for_user(self.normal_user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
        
        url = reverse('risk-alerts-list')
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)