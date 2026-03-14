from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from audit.models import AuditLog, RiskAlert, TransparencyTimeline
from audit.serializers import AuditLogSerializer
from audit.services import AuditService
from campaigns.models import Campaign, CampaignCategory 
from identity.models import NGO       
import uuid

User = get_user_model()

class AuditServiceTest(TestCase):
    def setUp(self):
        # 1. User መፍጠር
        self.user = User.objects.create_user(
            email="test@ethiotrust.com", 
            password="password123",
            full_name="Test User"
        )
        
        # 2. NGO መፍጠር
        self.ngo = NGO.objects.create(ngo_name="Test NGO", admin_user=self.user)
        
        # 3. Category መፍጠር
        self.category = CampaignCategory.objects.create(name="Health")
        
        # 4. Campaign መፍጠር (user=self.user ጨምረናል)
        self.campaign = Campaign.objects.create(
            title="Test Campaign", 
            ngo=self.ngo, 
            category=self.category, 
            user=self.user,        # ይህ ለ "user_id" error መፍትሄ ነው
            goal_amount=1000,
            end_date=timezone.now() + timedelta(days=30)
        )

    def test_log_action_success(self):
        log = AuditService.log_action(
            actor=self.user,
            action_type="CAMPAIGN_CREATE",
            table_name="CAMPAIGN",
            target_id=1,
            new_val={"title": "Test"}
        )
        self.assertIsNotNone(log)
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_create_risk_alert(self):
        alert = AuditService.create_risk_alert(
            campaign=self.campaign,
            alert_type="FRAUD_DETECTION",
            risk_level="HIGH",
            description="Suspicious keywords found"
        )
        self.assertEqual(RiskAlert.objects.count(), 1)

    def test_add_to_timeline(self):
        event = AuditService.add_to_timeline(
            campaign=self.campaign,
            event_type="FUNDS_DISBURSED",
            description="1000 ETB sent to Hospital"
        )
        self.assertEqual(TransparencyTimeline.objects.count(), 1)


class AuditSerializerTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="janedoe@test.com", 
            password="pass",
            full_name="Jane Doe" 
        )
        self.audit_log = AuditLog.objects.create(
            actor=self.user,
            action_type="LOGIN",
            affected_table="USER"
        )

    def test_audit_log_serializer_output(self):
        serializer = AuditLogSerializer(instance=self.audit_log)
        data = serializer.data
        self.assertEqual(data.get('actor_name'), "Jane Doe")


class AuditModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="admin@test.com", 
            password="pass",
            full_name="Admin User"
        )

    def test_audit_log_str_method(self):
        log = AuditLog.objects.create(actor=self.user, action_type="UPDATE", affected_table="PROFILE")
        expected_str = f"UPDATE by Admin User"
        self.assertEqual(str(log), expected_str)

    def test_risk_alert_default_status(self):
        alert = RiskAlert.objects.create(alert_type="OCR_FAIL", risk_level="LOW")
        self.assertEqual(alert.resolution_status, "OPEN")