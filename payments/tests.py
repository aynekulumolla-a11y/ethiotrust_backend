from django.test import TestCase
from django.contrib.auth import get_user_model
from decimal import Decimal
from django.utils import timezone
from django.db import IntegrityError
import datetime
import hmac
import hashlib
import json

from django.conf import settings

from payments.services import PaymentService
from rest_framework.test import APITestCase
from rest_framework import status
from django.urls import reverse
from unittest.mock import patch
from decimal import Decimal
from payments.models import Donation, SplitTransaction

from campaigns.models import Campaign, CampaignCategory
from identity.models import NGO
from rest_framework.exceptions import ValidationError
from payments.validators import validate_donation_amount


User = get_user_model()

class PaymentModelTest(TestCase):
    def setUp(self):
        """ለቴስት የሚያስፈልጉ መረጃዎችን በትክክለኛ የፊልድ ስሞች ማዘጋጀት"""
        # 1. User መፍጠር
        self.user = User.objects.create_user(
            email="test@ethiotrust.org", 
            password="password123",
            full_name="Test Donor"
        )
        
        # 2. NGO መፍጠር
        self.ngo = NGO.objects.create(
            ngo_name="Test NGO",
            license_number="12345",
            acso_certificate="ACSO-001",
            bank_account_chapa="1000123456",
            chapa_subaccount_id="TEST_SUB_123", # ይህንን መስመር ጨምር
            admin_user=self.user
        )

        # 3. Category መፍጠር
        self.category = CampaignCategory.objects.create(
            name="Medical",
            description="Medical support"
        )
        
        # 4. Campaign መፍጠር (ከ campaigns/models.py ጋር የተጣጣመ)
        self.campaign = Campaign.objects.create(
            user=self.user,             
            ngo=self.ngo,
            category=self.category,
            title="Help Test Campaign",
            description="Testing payments",
            goal_amount=Decimal('10000.00'), 
            end_date=timezone.now() + datetime.timedelta(days=30)
        )

    # --- 1. የልገሳ መዝገብ መፍጠር (Donation Creation) ---
    def test_donation_creation(self):
        donation = Donation.objects.create(
            user=self.user,
            campaign=self.campaign,
            amount=Decimal('100.00'),
            chapa_reference="TX-UNIT-001"
        )
        self.assertEqual(donation.amount, Decimal('100.00'))
        self.assertEqual(donation.payment_status, Donation.PaymentStatus.PENDING)
        self.assertIn("100.00", str(donation))
        print("✅ Donation Creation Test Passed!")

    # --- 2. የ 95/5 ክፍፍል ስሌት (Calculation Logic) ---
    def test_split_calculation_logic(self):
        amount = Decimal('1000.00')
        donation = Donation.objects.create(
            campaign=self.campaign,
            amount=amount,
            chapa_reference="TX-LOGIC-955"
        )
        
        # ክፍፍሉን እናሰላለን
        platform_fee = amount * Decimal('0.05')
        ngo_share = amount - platform_fee
        
        self.assertEqual(platform_fee, Decimal('50.00'))
        self.assertEqual(ngo_share, Decimal('950.00'))

        split = SplitTransaction.objects.create(
            donation=donation,
            ngo_share_95=ngo_share,
            platform_fee_5=platform_fee,
            ngo_bank_target=self.ngo.bank_account_chapa
        )
        self.assertEqual(split.ngo_share_95 + split.platform_fee_5, amount)
        print("✅ 95/5 Calculation Logic Test Passed!")

    # --- 3. የ One-to-One ግንኙነት (Duplicate Prevention) ---
    def test_duplicate_split_prevention(self):
        donation = Donation.objects.create(
            campaign=self.campaign,
            amount=Decimal('100.00'),
            chapa_reference="TX-UNIQUE-REF"
        )
        
        # የመጀመሪያው split በትክክል ይፈጠራል
        SplitTransaction.objects.create(
            donation=donation,
            ngo_share_95=Decimal('95.00'),
            platform_fee_5=Decimal('5.00'),
            ngo_bank_target="CBE-123"
        )
        
        # ሁለተኛውን ለመፍጠር ስንሞክር Error መምጣት አለበት
        with self.assertRaises(IntegrityError):
            SplitTransaction.objects.create(
                donation=donation,
                ngo_share_95=Decimal('95.00'),
                platform_fee_5=Decimal('5.00'),
                ngo_bank_target="CBE-123"
            )
        print("✅ Duplicate Split Prevention Test Passed!")

    # --- 4. የኢንዴክስ እና የስትሪንግ ውክልና (Consistency) ---
    def test_model_consistency(self):
        donation = Donation.objects.create(
            campaign=self.campaign,
            amount=Decimal('500.00'),
            chapa_reference="TX-CONSISTENCY-001"
        )
        # የ __str__ ውጤት 'Donation [ID]: [Amount]' ማካተቱን ማረጋገጥ
        self.assertIn(str(donation.amount), str(donation))
        self.assertTrue(donation.chapa_reference.startswith("TX-"))
        print("✅ Model Consistency Test Passed!")
class PaymentServiceAndValidatorTest(PaymentModelTest): # ቅድሙን ዳታ ለመጠቀም

    # 1. Validator Test
    def test_donation_amount_validator(self):
        """ዝቅተኛ የልገሳ መጠን መከበሩን መፈተሽ"""
        # ከ 5 ብር በታች ስህተት መሆኑን
        with self.assertRaises(ValidationError):
            validate_donation_amount(2)
        
        # 5 ብር ትክክል መሆኑን
        self.assertEqual(validate_donation_amount(5), 5)
        print("✅ Validator Test Passed!")

    # 2. Service Process Test (በጣም ወሳኝ!)
    def test_process_successful_donation(self):
        """ክፍያ ሲሳካ የካምፔይን ባላንስ መጨመሩን መፈተሽ"""
        # ሀ. ልገሳ መፍጠር
        donation = Donation.objects.create(
            campaign=self.campaign,
            amount=Decimal('500.00'),
            chapa_reference="TX-SERVICE-TEST"
        )
        
        # ለ. ክፍያው ተሳክቷል ብሎ ሰርቪሱን መጥራት
        raw_payload = {"status": "success"} # Fake payload
        PaymentService.process_successful_donation(donation.chapa_reference, raw_payload)
        
        # ሐ. ማረጋገጫ
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.current_balance, Decimal('500.00')) # ባላንሱ ጨምሯል?
        
        donation.refresh_from_db()
        self.assertEqual(donation.payment_status, Donation.PaymentStatus.SUCCESS) # Success ሆኗል?
        
        # መ. SplitTransaction ተፈጥሯል?
        self.assertTrue(SplitTransaction.objects.filter(donation=donation).exists())
        print("✅ Service Success Logic Test Passed!")
class PaymentIntegrationTest(PaymentModelTest): # ቀደም ሲል የፈጠርነውን ዳታ ይጠቀማል

    @patch('payments.integrations.chapa.requests.post')
    def test_full_donation_flow_integration(self, mock_post):
        # 0. NGO-ው subaccount እንዳለው እናረጋግጥ
        self.ngo.chapa_subaccount_id = "TEST_SUB_ID"
        self.ngo.save()

        # 1. Mock Response
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            'status': 'success',
            'data': {'checkout_url': 'https://test.chapa.co/pay/123'}
        }

        # 2. Call Service
        PaymentService.initialize_donation(
            user=self.user,
            campaign=self.campaign,
            amount=Decimal('100.00'),
            is_anonymous=False,
            email="donor@example.com",
            first_name="Abebe",
            last_name="Beso"
        )

        # 3. አሁን ቼክ እናድርግ
        args, kwargs = mock_post.call_args
        sent_payload = kwargs['json']
        
        # 'subaccount_id' መላኩን እናረጋግጥ
        self.assertIn('subaccount_id', sent_payload)
        self.assertEqual(sent_payload['subaccount_id'], "TEST_SUB_ID")
        print("✅ Fixed Integration Test Passed!")
        
class PaymentAPITest(APITestCase):
    def setUp(self):
        from identity.models import NGO
        from campaigns.models import Campaign, CampaignCategory
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        import datetime

        User = get_user_model()
        self.user = User.objects.create_user(email="api@test.com", password="pass", full_name="API User")
        self.ngo = NGO.objects.create(
            ngo_name="API NGO", license_number="API123", acso_certificate="ACSOAPI",
            bank_account_chapa="1000", admin_user=self.user, chapa_subaccount_id="SUB_API"
        )
        self.category = CampaignCategory.objects.create(name="Social")
        self.campaign = Campaign.objects.create(
            user=self.user, ngo=self.ngo, category=self.category, title="API Campaign",
            goal_amount=5000, end_date=timezone.now() + datetime.timedelta(days=1)
        )
        self.initiate_url = reverse('donate-initiate')
        self.webhook_url = reverse('chapa-webhook')

    # --- 1. Initiation API Test ---
    @patch('payments.services.PaymentService.initialize_donation')
    def test_initiate_donation_api_success(self, mock_init):
        mock_init.return_value = "https://test.chapa.co/checkout/fake-link"
        payload = {"campaign": self.campaign.id, "amount": "200.00", "is_anonymous": False}
        response = self.client.post(self.initiate_url, payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['checkout_url'], "https://test.chapa.co/checkout/fake-link")
        print("✅ API Initiation Test Passed!")

    # --- 2. Webhook Security & Async Trigger Test (አዲሱ) ---
    @patch('payments.tasks.async_process_webhook.delay')
    def test_webhook_processing_with_security_success(self, mock_celery_delay):
        webhook_payload = {
            "tx_ref": "TX-WEBHOOK-123",
            "status": "success",
            "amount": 500
        }
        
        # 🚨 ማስተካከያ፡ ዳታውን በትክክል ወደ JSON String እንቀይረው (ከነ ስፔሱ)
        # DRF በቴስት ጊዜ የሚልከውን አይነት ፎርማት ለመያዝ
        payload_json = json.dumps(webhook_payload, separators=(',', ':'))
        
        signature = hmac.new(
            settings.CHAPA_SECRET_KEY.encode('utf-8'),
            msg=payload_json.encode('utf-8'), # JSON String-ን Hash እናደርጋለን
            digestmod=hashlib.sha256
        ).hexdigest()

        response = self.client.post(
            self.webhook_url, 
            data=payload_json, # ቀጥታ JSON እንልካለን
            content_type='application/json',
            HTTP_X_CHAPA_SIGNATURE=signature
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        mock_celery_delay.assert_called_once()
        print("✅ API Webhook Security & Async Trigger Passed!")

    # --- 3. Webhook Security Failure Test ---
    def test_webhook_invalid_signature_denial(self):
        """የተሳሳተ Signature ሲላክ ውድቅ መደረጉን መፈተሽ"""
        webhook_payload = {"tx_ref": "FAKE", "status": "success"}
        payload_json = json.dumps(webhook_payload) # format ሳይሆን string እናዘጋጅ
        
        response = self.client.post(
            self.webhook_url, 
            data=payload_json, 
            content_type='application/json',
            HTTP_X_CHAPA_SIGNATURE="wrong-hash"
        )
        
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        print("✅ API Webhook Security Denial Passed!")

    # --- 4. Full Task Integration Test (E2E) ---
    def test_async_process_webhook_task_logic(self):
        """የ Celery ታስኩ (task) በእውነት ሰርቪሱን ጠርቶ ዳታቤዝ እንደሚያስተካክል መፈተሽ"""
        from payments.tasks import async_process_webhook
        
        donation = Donation.objects.create(
            campaign=self.campaign,
            amount=Decimal('1000.00'),
            chapa_reference="TX-TASK-INT"
        )
        
        # ታስኩን በቀጥታ (Synchronously) እንጥራው
        async_process_webhook("TX-TASK-INT", {"status": "success"})
        
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.current_balance, Decimal('1000.00'))
        
        donation.refresh_from_db()
        self.assertEqual(donation.payment_status, Donation.PaymentStatus.SUCCESS)
        print("✅ Task Logic Integration Test Passed!")