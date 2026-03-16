"""
API Tests for the Dashboard Module.

Ensures role-based access control (RBAC) and data isolation between 
Super-Admins and NGO-Admins are strictly enforced.
"""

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
        # 1. Setup Super Admin
        self.super_admin = User.objects.create_superuser(
            email="admin@ethiotrust.com", 
            password="password123", 
            full_name="System Administrator"
        )
        
        # 2. Setup NGO Admin & Organization
        self.ngo_admin = User.objects.create_user(
            email="ngo@save.org", 
            password="password123", 
            full_name="Charity Manager"
        )
        self.ngo_admin.role = C.ROLES['NGO_ADMIN']
        self.ngo_admin.save()

        self.ngo = NGO.objects.create(
            ngo_name="Save Charity", 
            is_active=True,
            admin_user=self.ngo_admin
        )
        
        # Link user to NGO (assuming a OneToOne or ForeignKey exists)
        self.ngo_admin.ngo = self.ngo
        self.ngo_admin.save()

        # 3. Setup Mock Data (Category, Campaign, Donation)
        self.category = CampaignCategory.objects.create(name="Health", is_active=True)
        self.campaign = Campaign.objects.create(
            title="Emergency Health Fund", 
            user=self.super_admin, 
            ngo=self.ngo, 
            category=self.category, 
            goal_amount=1000, 
            current_balance=500, 
            status=C.CAMPAIGN_STATUS['LIVE'],
            end_date=timezone.now() + timedelta(days=30)
        )
        
        Donation.objects.create(
            campaign=self.campaign, 
            amount=500, 
            payment_status='SUCCESS'
        )

        self.url = reverse('dashboard-summary')

    def test_super_admin_can_view_global_stats(self):
        """Verify that Super Admins can access the system-wide overview."""
        self.client.force_authenticate(user=self.super_admin)
        response = self.client.get(self.url)
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data.get('user_role'), C.ROLES['SUPER_ADMIN'])
        self.assertIn('platform_health', response.data.get('overview', {}))

    def test_ngo_admin_is_restricted_to_own_data(self):
        """Verify that NGO Admins only see statistics related to their organization."""
        self.client.force_authenticate(user=self.ngo_admin)
        response = self.client.get(self.url)
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data.get('user_role'), C.ROLES['NGO_ADMIN'])
        self.assertEqual(response.data.get('ngo_name'), "Save Charity")
        
        # Validate isolation: Ensure total_raised matches the NGO's campaign only
        raised_amount = response.data['overview']['impact']['total_raised']
        self.assertEqual(float(raised_amount), 500.0)

    def test_unauthenticated_requests_are_rejected(self):
        """Ensure that anonymous users cannot access the dashboard."""
        self.client.force_authenticate(user=None)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_dashboard_response_structure_is_valid(self):
        """Verify the JSON keys in the response match the expected schema."""
        self.client.force_authenticate(user=self.super_admin)
        response = self.client.get(self.url)
        
        expected_keys = ['user_role', 'overview', 'timestamp'] # Add other keys you expect
        for key in expected_keys:
            self.assertIn(key, response.data)