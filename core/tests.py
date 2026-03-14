from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from django.utils import timezone  
from datetime import timedelta
from identity.models import User, NGO
from campaigns.models import Campaign, CampaignCategory
from payments.models import Donation
from core import constants as C

class DashboardAPITests(APITestCase):
    def setUp(self):
        # 1. Super Admin መፍጠር
        self.super_admin = User.objects.create_superuser(
            email="admin@ethiotrust.com", 
            password="password123", 
            full_name="Super Admin"
        )
        
        # 2. NGO Admin መፍጠር
        self.ngo_admin = User.objects.create_user(
            email="ngo@save.org", 
            password="password123", 
            full_name="NGO Admin"
        )
        self.ngo_admin.role = C.ROLES['NGO_ADMIN']
        self.ngo_admin.save()

        # 3. NGOውን መፍጠር
        self.ngo = NGO.objects.create(
            ngo_name="Save Charity", 
            is_active=True,
            admin_user=self.ngo_admin
        )
        
        self.ngo_admin.ngo = self.ngo
        self.ngo_admin.save()

        # 4. ካምፔይን መፍጠር (አሁን end_date ጨምረናል)
        self.category = CampaignCategory.objects.create(name="Health", is_active=True)
        self.campaign = Campaign.objects.create(
            title="Test Campaign", 
            user=self.super_admin, 
            ngo=self.ngo, 
            category=self.category, 
            goal_amount=1000, 
            current_balance=500, 
            status=C.CAMPAIGN_STATUS['LIVE'],
            end_date=timezone.now() + timedelta(days=30)  # <--- ይሄ ነው መፍትሄው!
        )
        
        # 5. ልገሳ መፍጠር
        Donation.objects.create(
            campaign=self.campaign, 
            amount=500, 
            payment_status='SUCCESS'
        )

        self.url = reverse('dashboard-summary')
    def test_super_admin_dashboard_access(self):
        """Super Admin ሁሉንም የሲስተም ዳታ ማየት መቻሉን ቼክ ማድረግ"""
        self.client.force_authenticate(user=self.super_admin)
        response = self.client.get(self.url)
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('platform_health', response.data['overview'])
        self.assertEqual(response.data['user_role'], "SUPER_ADMIN")

    def test_ngo_admin_data_isolation(self):
        """NGO Admin የራሱን ድርጅት ዳታ ብቻ ማየቱን ቼክ ማድረግ"""
        self.client.force_authenticate(user=self.ngo_admin)
        response = self.client.get(self.url)
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # የራሱን NGO ስም ማግኘቱን ማረጋገጥ
        self.assertEqual(response.data['ngo_name'], "Save Charity")
        # የፋይናንስ ሰመሪው በትክክል መምጣቱን ማረጋገጥ
        self.assertEqual(response.data['overview']['impact']['total_raised'], 500)

    def test_unauthenticated_access_denied(self):
        """Login ያላደረገ ሰው እንዳያይ መከልከሉን ማረጋገጥ"""
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)