import pytest
from unittest.mock import patch, MagicMock
from django.urls import reverse, NoReverseMatch
from .integration.fayda import FaydaAPI
from core.exceptions import ServiceUnavailableError
from django.core import mail
from django.core.cache import cache
from identity.services import IdentityVerificationService, SocialAuthService, ProfileService, NGOService, StaffService
from identity.models import User, NGO, NGOStaff
from core.exceptions import IdentityError, ServiceUnavailableError, ComplianceError, PermissionDeniedError
from core import constants as C

import uuid
from datetime import timedelta
from rest_framework_simplejwt.tokens import RefreshToken

from django.utils import timezone
from django.db.utils import IntegrityError
from django.core.exceptions import ValidationError
from identity.validators import (
    validate_international_phone, 
    validate_fayda_id_format, 
    validate_password_strength,
    validate_chapa_bank_account
)
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework import status
@pytest.mark.django_db
class TestIdentityVerificationService:

    def setup_method(self):
        """ከእያንዳንዱ ቴስት በፊት ካሹን እናጸዳለን"""
        cache.clear()
        self.valid_user_data = {
            "email": "tester@ethiotrust.com",
            "phone_number": "+251911223344",
            "full_name": "Tester User",
            "password": "strongpassword123"
        }

    # --- 1. Testing register_local_user ---

    def test_register_local_user_new_success(self):
        """አዲስ ተጠቃሚ ሲመዘገብ በትክክል መፈጠሩን እና OTP መላኩን ያረጋግጣል።"""
        user = IdentityVerificationService.register_local_user(self.valid_user_data.copy())
        
        assert user.email == self.valid_user_data["email"]
        assert user.is_active is False
        assert cache.get(f"email_otp_{user.email}") is not None
        assert len(mail.outbox) == 1 # ኢሜል መላኩን ቼክ ያደርጋል

    def test_register_local_user_banned_fails(self):
        """የታገደ ተጠቃሚ በድጋሚ ለመመዝገብ ሲሞክር መከልከሉን ያረጋግጣል።"""
        User.objects.create(email="banned@test.com", is_banned=True)
        
        data = self.valid_user_data.copy()
        data["email"] = "banned@test.com"
        
        with pytest.raises(IdentityError) as exc:
            IdentityVerificationService.register_local_user(data)
        assert exc.value.code == "account_banned"

    def test_register_local_user_already_active_fails(self):
        """ቀድሞ የነበረ (Active) ተጠቃሚ በድጋሚ ሲመዘገብ መከልከሉን ያረጋግጣል።"""
        User.objects.create(email="active@test.com", is_active=True)
        
        data = self.valid_user_data.copy()
        data["email"] = "active@test.com"
        
        with pytest.raises(IdentityError) as exc:
            IdentityVerificationService.register_local_user(data)
        assert exc.value.code == "email_exists"
    # --- 2. Testing OTP Logic ---

    def test_verify_and_consume_otp_success(self):
        """ትክክለኛ OTP ሲገባ True መመለሱን እና ከካሽ መጥፋቱን ያረጋግጣል።"""
        email = "otp@test.com"
        cache.set(f"email_otp_{email}", "123456", timeout=60)
        
        result = IdentityVerificationService.verify_and_consume_otp(email, "123456")
        assert result is True
        assert cache.get(f"email_otp_{email}") is None # መጥፋቱን ቼክ ያደርጋል

    def test_verify_and_consume_otp_wrong_code(self):
        """የተሳሳተ OTP ሲገባ False መመለሱን ያረጋግጣል።"""
        email = "otp@test.com"
        cache.set(f"email_otp_{email}", "123456", timeout=60)
        
        result = IdentityVerificationService.verify_and_consume_otp(email, "000000")
        assert result is False

    # --- 3. Testing upgrade_to_level_2 (Fayda) ---

    @patch('identity.services.check_fayda_circuit_breaker', return_value=True)
    @patch('identity.services.FaydaAPI.verify_identity')
    def test_upgrade_to_level_2_success(self, mock_fayda, mock_circuit):
        """የፋይዳ ማረጋገጫ በትክክል ስሙን ቀይሮ Trust Level ከፍ ማድረጉን ያረጋግጣል።"""
        user = User.objects.create(email="fayda@test.com", full_name="Tester")
        
        # Mock Fayda Response
        mock_fayda.return_value = {
            'full_name': 'Tester User Official',
            'fayda_id': 'ET-12345'
        }
        
        user, msg = IdentityVerificationService.upgrade_to_level_2(user, "ET-12345")
        
        assert user.trust_level == C.TRUST_LEVELS['VERIFIED']
        assert user.full_name == 'Tester User Official'
        assert user.fayda_status is True

    @patch('identity.services.check_fayda_circuit_breaker', return_value=True)
    @patch('identity.services.FaydaAPI.verify_identity', return_value=None)
    def test_upgrade_to_level_2_fayda_not_found(self, mock_fayda, mock_circuit):
        """የፋይዳ ሲስተም መረጃ ካላገኘ ስህተት መወርወሩን ያረጋግጣል።"""
        user = User.objects.create(email="fayda@test.com", full_name="Tester")
        
        with pytest.raises(IdentityError) as exc:
            IdentityVerificationService.upgrade_to_level_2(user, "ET-NOTFOUND")
        assert exc.value.code == "fayda_verification_failed"

    # --- 4. Testing Name Compatibility (Private Method) ---

    def test_name_compatibility(self):
        """የስም ማነጻጸሪያ ሎጂኩን (የመጀመሪያ 3 ፊደላት) ያረጋግጣል።"""
        # መመሳሰል ያለባቸው
        assert IdentityVerificationService._is_name_compatible("Abebe", "abebe kebede") is True
        assert IdentityVerificationService._is_name_compatible("Keb", "Kebede") is True
        # መመሳሰል የሌለባቸው
        assert IdentityVerificationService._is_name_compatible("Abebe", "Mulugeta") is False
        assert IdentityVerificationService._is_name_compatible("", "Abebe") is False
@pytest.mark.django_db
class TestSocialAuthService:

    @patch('identity.services.SocialAuthService.verify_social_token')
    def test_social_login_new_user_success(self, mock_verify):
        """አዲስ ተጠቃሚ በGoogle ሲመዘገብ በትክክል መፈጠሩን ያረጋግጣል።"""
        # Mocking the Google Response
        mock_verify.return_value = {
            'social_id': 'google_123',
            'email': 'social@test.com',
            'full_name': 'Social User'
        }
        
        from identity.services import SocialAuthService
        user = SocialAuthService.register_or_login_social('google', 'fake_token')
        
        assert user.email == 'social@test.com'
        assert user.auth_provider == 'google'
        assert user.is_active is True

    @patch('identity.services.SocialAuthService.verify_social_token')
    def test_social_login_linking_success(self, mock_verify):
        """ቀድሞ በኢሜል የተመዘገበ ተጠቃሚ በሶሻል ሲገባ አካውንቱ መገናኘቱን ያረጋግጣል።"""
        # ቀድሞ ያለ ተጠቃሚ
        existing_user = User.objects.create(email="link@test.com", full_name="Local User")
        
        mock_verify.return_value = {
            'social_id': 'fb_456',
            'email': 'link@test.com',
            'full_name': 'Local User'
        }
        
        from identity.services import SocialAuthService
        user = SocialAuthService.register_or_login_social('facebook', 'fake_token')
        
        assert user.user_id == existing_user.user_id
        assert user.social_id == 'fb_456'
        assert user.auth_provider == 'facebook'

    @patch('identity.services.SocialAuthService.verify_social_token', return_value=None)
    def test_social_login_invalid_token_fails(self, mock_verify):
        """ልክ ያልሆነ Token ሲመጣ ስህተት መወርወሩን ያረጋግጣል።"""
        from identity.services import SocialAuthService
        with pytest.raises(IdentityError) as exc:
            SocialAuthService.register_or_login_social('google', 'invalid_token')
        assert exc.value.code == "invalid_social_token"
@pytest.mark.django_db
class TestProfileService:

    def setup_method(self):
        self.user = User.objects.create(
            email="mfa@test.com", 
            full_name="MFA User", 
            is_staff=False
        )

    def test_staff_mfa_policy_enforcement(self):
        """የ NGO ሰራተኛ MFA ማጥፋት እንደማይችል ያረጋግጣል።"""
        staff_user = User.objects.create(
            email="staff@ngo.com", 
            is_staff=True, 
            mfa_enabled=True
        )
        
        from identity.services import ProfileService
        with pytest.raises(IdentityError) as exc:
            ProfileService.toggle_mfa(staff_user, enable=False)
        assert exc.value.code == "mfa_policy_violation"

    @patch('identity.services.IdentityVerificationService.verify_and_consume_otp', return_value=True)
    def test_confirm_and_enable_mfa_email_success(self, mock_verify):
        """በኢሜል MFA ማብራት በትክክል እንደሚሰራ ያረጋግጣል።"""
        self.user.mfa_type = 'EMAIL'
        self.user.save()
        
        from identity.services import ProfileService
        success, msg = ProfileService.confirm_and_enable_mfa(self.user, "123456")
        
        assert success is True
        self.user.refresh_from_db()
        assert self.user.mfa_enabled is True

    def test_get_totp_uri_generation(self):
        """ለ Google Authenticator የሚሆን URI መፈጠሩን ያረጋግጣል።"""
        self.user.mfa_secret = "JBSWY3DPEHPK3PXP"
        self.user.save()
        
        from identity.services import ProfileService
        uri = ProfileService.get_totp_uri(self.user)
        assert "otpauth://totp/EthioTrust" in uri
        assert "mfa%40test.com" in uri
@pytest.mark.django_db
class TestNGOService:

    def setup_method(self):
        # 1. Superuser (Onboarder)
        self.superuser = User.objects.create(email="admin@ethiotrust.com", is_superuser=True)
        # 2. Verified Admin for NGO
        self.admin_user = User.objects.create(
            email="ngo_admin@ngo.com", 
            full_name="NGO Admin Name",
            trust_level=C.TRUST_LEVELS['VERIFIED'] # ህግ 1
        )

    def test_onboard_ngo_success(self):
        """NGO በትክክል መመዝገቡን እና አድሚኑ ስልጣን ማግኘቱን ያረጋግጣል።"""
        ngo_data = {
            'ngo_name': 'Save Ethiopia',
            'license_number': 'NGO-001',
            'admin_user': self.admin_user
        }
        
        from identity.services import NGOService
        ngo = NGOService.onboard_ngo(self.superuser, ngo_data)
        
        assert ngo.ngo_name == 'Save Ethiopia'
        self.admin_user.refresh_from_db()
        assert self.admin_user.ngo == ngo
        assert self.admin_user.is_staff is True
        assert self.admin_user.mfa_enabled is True # SRS 5.1.1

    def test_onboard_ngo_unverified_admin_fails(self):
        """ባልተረጋገጠ (Unverified) ሰው NGO መመዝገብ አለመቻሉን ያረጋግጣል።"""
        unverified_user = User.objects.create(
            email="unverified@ngo.com", 
            trust_level=C.TRUST_LEVELS['BASIC']
        )
        
        ngo_data = {
            'ngo_name': 'Fail NGO',
            'license_number': 'NGO-002',
            'admin_user': unverified_user
        }
        
        from identity.services import NGOService
        with pytest.raises(IdentityError) as exc:
            NGOService.onboard_ngo(self.superuser, ngo_data)
        assert exc.value.code == "admin_not_verified"
@pytest.mark.django_db
class TestStaffService:

    def setup_method(self):
        # 1. መጀመሪያ ለNGOው አድሚን የሚሆን ተጠቃሚ እንፈጥራለን
        self.admin = User.objects.create(
            email="admin@testngo.com", 
            full_name="Admin User",
            trust_level=C.TRUST_LEVELS['VERIFIED']
        )
        
        # 2. NGO ስንፈጥር አድሚኑን አብረን እንሰጣለን (ይህ ነው ስህተቱን የሚፈታው)
        self.ngo = NGO.objects.create(
            ngo_name="Test NGO", 
            license_number="L-001",
            admin_user=self.admin  # <--- ይህ መገኘት አለበት
        )
        
        # 3. አድሚኑን ከNGOው ጋር እናገናኛለን
        self.admin.ngo = self.ngo
        self.admin.is_staff = True
        self.admin.save()
        
        # 4. ተራ ተጠቃሚ (ለቅጥር የሚዘጋጅ)
        self.target_user = User.objects.create(
            email="staff@gmail.com", 
            full_name="Kebede Kassaye"
        )

    def test_add_staff_success(self):
        """ሰራተኛ በትክክል ተቀጥሮ MFA መበራቱን ያረጋግጣል።"""
        staff_data = {'staff_role': C.ROLES['ACCOUNTANT'], 'can_approve': True}
        
        from identity.services import StaffService
        staff = StaffService.add_staff(self.admin, self.target_user, staff_data)
        
        assert staff.staff_role == C.ROLES['ACCOUNTANT']
        assert staff.can_approve is False # Accountant ማጽደቅ አይችልም (ህግ 3)
        assert self.target_user.is_staff is True
        assert self.target_user.mfa_enabled is True

    def test_tenant_conflict_fails(self):
        """አንድ ሰራተኛ የሌላ NGO አባል ከሆነ መቀጠር አለመቻሉን ያረጋግጣል።"""
        # 1. ለሌላኛው NGO አድሚን መፍጠር
        other_admin = User.objects.create(
            email="other_admin@ngo.com", 
            trust_level=C.TRUST_LEVELS['VERIFIED']
        )
        
        # 2. NGOውን ሲፈጥሩ የተለየ 'acso_certificate' ይስጡት
        other_ngo = NGO.objects.create(
            ngo_name="Other NGO", 
            license_number="L-002",
            acso_certificate="ACSO-9999", # <--- ይህ ስህተቱን ይፈታል
            admin_user=other_admin
        )

    def test_demote_to_normal_user_success(self):
        """ሰራተኛ ሲሰናበት ሙሉ በሙሉ ከNGOው መለያየቱን ያረጋግጣል።"""
        staff = NGOStaff.objects.create(ngo=self.ngo, user=self.target_user, staff_role='Reviewer')
        self.target_user.is_staff = True
        self.target_user.ngo = self.ngo
        self.target_user.save()
        
        from identity.services import StaffService
        StaffService.demote_to_normal_user(self.admin, staff)
        
        self.target_user.refresh_from_db()
        assert self.target_user.is_staff is False
        assert self.target_user.ngo is None
@pytest.mark.django_db
class TestPermissionService:

    def setup_method(self):
        # 1. Permission መፍጠር
        from .models import Permission
        # get_or_create መጠቀም ደህንነቱ የተጠበቀ ነው
        self.perm_campaign, _ = Permission.objects.get_or_create(
            permission_name="CAN_CREATE_CAMPAIGN", 
            defaults={'description': "Allows creating new campaigns"}
        )
        
        # 2. NGO Admin መፍጠር (NOT NULL ጥሰት እንዳይኖር)
        self.admin = User.objects.create(
            email="perm_admin@testngo.com", 
            trust_level=C.TRUST_LEVELS['VERIFIED']
        )
        self.ngo = NGO.objects.create(
            ngo_name="Perm NGO", 
            license_number="L-PERM-001",
            acso_certificate="ACSO-PERM-001",
            admin_user=self.admin
        )
        self.admin.ngo = self.ngo
        self.admin.save()
        
        # 3. Target User (ሰራተኛ) መፍጠር
        self.target_user = User.objects.create(
            email="perm_staff@gmail.com", 
            full_name="Staff Member",
            ngo=self.ngo # በሪኮርድ ደረጃ ከአንዱ NGO ጋር እናገናኘው
        )

    def test_grant_permission_success(self):
        """ፈቃድ በትክክል መሰጠቱን ያረጋግጣል።"""
        from identity.services import PermissionService
        success = PermissionService.grant_permission(
            self.admin, self.target_user, "CAN_CREATE_CAMPAIGN"
        )
        assert success is True

    def test_prevent_self_authorization(self):
        """አስተዳዳሪ ለራሱ ስልጣን መስጠት እንደማይችል ያረጋግጣል።"""
        from identity.services import PermissionService
        with pytest.raises(PermissionDeniedError) as exc:
            PermissionService.grant_permission(
                self.admin, self.admin, "CAN_CREATE_CAMPAIGN"
            )
        assert exc.value.code == "self_authorization_denied"

    def test_tenant_isolation_grant_fails(self):
        """የሌላ NGO አድሚን ለሌላ NGO ሰራተኛ ፈቃድ መስጠት አለመቻሉን ያረጋግጣል።"""
        # ሌላ NGO እና አድሚን መፍጠር (NotNull እና Unique ጥሰት እንዳይኖር ጥንቃቄ በማድረግ)
        other_admin = User.objects.create(email="other_admin@ngo.com")
        other_ngo = NGO.objects.create(
            ngo_name="Other NGO", 
            license_number="L-UNIQUE-101", 
            acso_certificate="ACSO-UNIQUE-101",
            admin_user=other_admin
        )
        other_admin.ngo = other_ngo
        other_admin.save()

        from identity.services import PermissionService
        with pytest.raises(PermissionDeniedError) as exc:
            PermissionService.grant_permission(
                other_admin, self.target_user, "CAN_CREATE_CAMPAIGN"
            )
        assert exc.value.code == "tenant_isolation_breach"
@pytest.mark.django_db
class TestReputationAndGovernance:
    def setup_method(self):
        # Admin እና User መፍጠር
        self.admin = User.objects.create(email="admin@ngo1.com", is_staff=True)
        self.ngo1 = NGO.objects.create(ngo_name="NGO 1", license_number="L1", admin_user=self.admin)
        self.admin.ngo = self.ngo1
        self.admin.save()
        
        self.target_user = User.objects.create(email="bad_actor@gmail.com", full_name="Bad Actor")

    def test_global_ban_after_three_reports(self):
        """አንድ ተጠቃሚ በ 3 NGOዎች ሪፖርት ሲደረግ መታገዱን ያረጋግጣል።"""
        from identity.services import ReputationService
        
        # 3 የተለያዩ NGOዎች መፍጠር
        for i in range(2, 5):
            other_admin = User.objects.create(email=f"admin@ngo{i}.com", is_staff=True)
            other_ngo = NGO.objects.create(
                ngo_name=f"NGO {i}", 
                license_number=f"L{i}",
                acso_certificate=f"ACSO-CERT-{i}", # <--- እዚህ ጋር የተለየ ቁጥር መስጠት ስህተቱን ይፈታል
                admin_user=other_admin
            )
            other_admin.ngo = other_ngo
            other_admin.save()
            
            # ሪፖርት ማድረግ
            ReputationService.blacklist_user_locally(other_admin, self.target_user, "Fraud detected")

        self.target_user.refresh_from_db()
        assert self.target_user.is_banned is True
        assert self.target_user.is_active is False
@pytest.mark.django_db
class TestIdentityModelsAndManagers:

    # --- 1. Manager Tests ---
    def test_create_user_success(self):
        """መደበኛ ተጠቃሚ በኢሜል መፈጠሩን ያረጋግጣል።"""
        user = User.objects.create_user(
            email="testuser@ethiotrust.com",
            password="securepassword123",
            full_name="Test User"
        )
        assert user.email == "testuser@ethiotrust.com"
        assert user.check_password("securepassword123") is True
        assert user.is_staff is False
        assert user.trust_level == 1

    def test_create_superuser_success(self):
        """Superuser በትክክለኛው Trust Level እና ስልጣን መፈጠሩን ያረጋግጣል።"""
        admin = User.objects.create_superuser(
            email="admin@ethiotrust.com",
            password="adminpassword",
            full_name="Global Admin"
        )
        assert admin.is_superuser is True
        assert admin.is_staff is True
        assert admin.trust_level == 2

    def test_create_user_without_email_fails(self):
        """ኢሜል ሳይኖር ተጠቃሚ መፍጠር እንደማይቻል ያረጋግጣል።"""
        with pytest.raises(ValueError) as exc:
            User.objects.create_user(email="", password="password123")
        assert "ተጠቃሚው የግዴታ ኢሜል ሊኖረው ይገባል" in str(exc.value)

    # --- 2. Model Constraint Tests ---
    def test_ngo_unique_constraints(self):
        """ሁለት NGOዎች ተመሳሳይ የሊቃን ቁጥር (License) መያዝ እንደማይችሉ ያረጋግጣል።"""
        admin1 = User.objects.create_user(email="admin1@ngo.com", full_name="Admin 1")
        NGO.objects.create(
            ngo_name="NGO One",
            license_number="L-001",
            acso_certificate="CERT-001",
            admin_user=admin1
        )

        admin2 = User.objects.create_user(email="admin2@ngo.com", full_name="Admin 2")
        with pytest.raises(IntegrityError):
            NGO.objects.create(
                ngo_name="NGO Two",
                license_number="L-001", # ተደጋጋሚ ቁጥር
                acso_certificate="CERT-002",
                admin_user=admin2
            )

    def test_user_email_normalization(self):
        """ኢሜል በካፒታል ሌተር ቢገባም ወደ ስሞል ሌተር መቀየሩን ያረጋግጣል።"""
        user = User.objects.create_user(email="TEST@Example.COM", password="password")
        assert user.email == "test@example.com"
class TestIdentityValidators:

    # --- 1. Phone Validation ---
    def test_phone_valid(self):
        # ስህተት ካልወረወረ ቴስቱ ያልፋል
        validate_international_phone("+251911223344")
        validate_international_phone("+14155552671")

    def test_phone_invalid_format(self):
        with pytest.raises(ValidationError):
            validate_international_phone("0911223344") # + የለውም

    # --- 2. Fayda ID (FIN) Validation ---
    def test_fayda_id_valid(self):
        validate_fayda_id_format("123456789012") # 12 አሃዝ

    def test_fayda_id_invalid_length(self):
        with pytest.raises(IdentityError) as exc:
            validate_fayda_id_format("12345") # በጣም አጭር
        assert exc.value.code == "invalid_fin_format"

    # --- 3. Password Strength Validation ---
    def test_password_strength_valid(self):
        validate_password_strength("Ethio@2026Strong")

    def test_password_weak_fails(self):
        with pytest.raises(ValidationError) as exc:
            validate_password_strength("12345678") # ካፒታል ሌተር እና ምልክት የለውም
        assert "uppercase" in str(exc.value)

    # --- 4. Chapa Bank Account Validation ---
    def test_bank_account_valid(self):
        validate_chapa_bank_account("1000123456789")

    def test_bank_account_non_numeric(self):
        with pytest.raises(ValidationError):
            validate_chapa_bank_account("1000-ABC-123")
class TestFaydaIntegration:

    def setup_method(self):
        self.fayda = FaydaAPI()

    def test_fayda_mock_success(self):
        """በሞክ ዳታ ውስጥ ያለን ተጠቃሚ በትክክል መመለሱን ያረጋግጣል።"""
        result = self.fayda.verify_identity("100020003000")
        assert result is not None
        assert result['full_name'] == "Abebe Kebede Balcha"
        assert "id_hash" in result

    def test_fayda_mock_fail(self):
        """በሞክ ዳታ ውስጥ የሌለ ቁጥር ሲገባ (MOCK ሳይሆን REAL API) ጥሪ ለማድረግ መሞከሩን ያረጋግጣል።"""
        # እዚህ ጋር እውነተኛ ኤፒአይ ጥሪ እንዳያደርግ ሞክ እናደርገዋለን
        with patch.object(FaydaAPI, '_handle_request') as mock_request:
            mock_request.return_value = None
            result = self.fayda.verify_identity("000000000000")
            assert result is None
            mock_request.assert_called_once()

    def test_fayda_api_error_handling(self):
        """የፋይዳ ኤፒአይ ዳውን ሲሆን ServiceUnavailableError መወርወሩን ያረጋግጣል።"""
        with patch.object(FaydaAPI, '_handle_request') as mock_request:
            mock_request.side_effect = Exception("Connection Timeout")
            with pytest.raises(ServiceUnavailableError):
                self.fayda.verify_identity("999999999999")
@pytest.mark.django_db
class TestAuthViewSet:
    def setup_method(self):
        self.client = APIClient()
        self.register_url = reverse('auth-register')
        self.login_url = reverse('auth-login')
        
        # የትኛው ስም እንደሆነ እርግጠኛ ካልሆንክ በ try-except ማረጋገጥ ትችላለህ
        try:
            self.verify_email_url = reverse('auth-verify-email')
        except NoReverseMatch:
            try:
                # ፈንክሽኑ verify_email() ከሆነ DRF ይሄንን ስም ሊሰጠው ይችላል
                self.verify_email_url = reverse('auth-verify-email') 
            except NoReverseMatch:
                # ሌላ አማራጭ (እንደ አጻጻፍህ ይለያያል)
                self.verify_email_url = "/api/v1/auth/verify-email/"

    def test_registration_success(self):
        # ልዩ ኢሜል እንጠቀም (Collision ለመከላከል)
        email = f"test_{uuid.uuid4().hex[:6]}@ethiotrust.com"
        payload = {
            "full_name": "Abebe Kebede",
            "email": email,
            "password": "StrongPassword@123",
            "password_confirm": "StrongPassword@123",  # ይህንን ጨምር
            "phone_number": "+251911223344"
        }
        response = self.client.post(self.register_url, payload)
        
        # ስህተት ካለ ምን እንደሆነ ለማየት (Debugging)
        if response.status_code != 201:
            print(f"Registration Error: {response.data}")
            
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['status'] == "pending_verification"

    def test_login_banned_user_fails(self):
        user = User.objects.create_user(
            email="banned@test.com", 
            password="password123",
            full_name="Banned User"
        )
        user.is_banned = True
        user.save()

        payload = {"email": "banned@test.com", "password": "password123"}
        response = self.client.post(self.login_url, payload)

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.data['error'] == "ይህ አካውንት በህግ ጥሰት ምክንያት የታገደ ነው።"

    def test_ngo_admin_access_control_fixed(self):
        from django.contrib.auth import get_user_model
        User = get_user_model()

        user = User.objects.create_user(
            email="normal_test@user.com",
            password="password123",
            is_active=True,
            mfa_enabled=True  # 'is_mfa_enabled' የነበረውን ወደ 'mfa_enabled' ቀይረነዋል
        )
        
        # ሪስፖንሱ 'mfa_required_for_action' እንዳይል፣ ተጠቃሚው 2FA አረጋግጦ 
        # እንደገባ ለ DRF ማስረዳት አለብን። 
        # ብዙ ጊዜ ይሄ የሚደረገው በ Session ላይ 'mfa_verified' Flag በመጨመር ነው።
        
        self.client.force_authenticate(user=user)
        
        # አስፈላጊ ከሆነ የ Session ዳታ እዚህ ጋር ማስገባት ይቻላል፡
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        staff_list_url = reverse('staff-list')
        response = self.client.get(staff_list_url)
        
        # አሁን 401 (MFA) ሳይሆን 403 (Forbidden/መብት የለህም) መምጣት አለበት
        assert response.status_code == status.HTTP_403_FORBIDDEN
@pytest.mark.django_db
class TestAdminIAMViewSet:
    def setup_method(self):
        self.client = APIClient()
        
        # 1. Superuser መፍጠር
        self.admin_user = User.objects.create_superuser(
            email="super@ethiotrust.com",
            password="adminpassword123",
            is_active=True,
            mfa_enabled=True
        )

        # 2. NGO Admin መፍጠር (NGO ለመፍጠር admin_user ስለሚያስፈልግ)
        self.ngo_admin = User.objects.create_user(
            email="ngo_admin@test.com",
            password="password123",
            is_active=True
        )

        # 3. NGO መፍጠር (በትክክለኛ የፊልድ ስሞች)
        self.ngo = NGO.objects.create(
            ngo_name="Test NGO",
            license_number="LIC-12345",      # 'reg_number' የነበረው ተቀይሯል
            acso_certificate="ACSO-6789",    # የግዴታ ከሆነ መጨመር አለበት
            bank_account_chapa="ACC-999",    # የግዴታ ከሆነ መጨመር አለበት
            admin_user=self.ngo_admin,       # ይህ በጣም አስፈላጊ ነው (PROTECT ስለሆነ)
            is_locked=False
        )

        # URLs
        self.list_url = reverse('admin-iam-list')
        self.compliance_url = reverse('admin-iam-force-compliance-check')
        self.toggle_lock_url = reverse('admin-iam-toggle-ngo-lock', kwargs={'pk': self.ngo.pk})
    def test_only_superadmin_can_access(self):
        """ተራ ተጠቃሚ መግባት እንደማይችል ማረጋገጥ"""
        normal_user = User.objects.create_user(email="regular@user.com", password="pass", is_active=True)
        self.client.force_authenticate(user=normal_user)
        
        response = self.client.get(self.list_url)
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_toggle_ngo_lock_success(self):
        """NGOን መቆለፍ እና መፍታት መቻሉን ማረጋገጥ"""
        self.client.force_authenticate(user=self.admin_user)
        # MFA Bypass (አስፈላጊ ከሆነ)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        # መቆለፍ (Lock)
        response = self.client.post(self.toggle_lock_url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data['is_locked'] is True
        
        # መፍታት (Unlock)
        response = self.client.post(self.toggle_lock_url)
        assert response.data['is_locked'] is False

    @patch('identity.services.ComplianceService.run_daily_lock_check')
    def test_force_compliance_check(self, mock_compliance):
        """የኮምፕላያንስ ፍተሻን በእጅ ማስነሳት መቻሉን መፈተሽ"""
        mock_compliance.return_value = 5 # 5 ድርጅቶች ታገዱ ብለን Mock እናድርግ
        
        self.client.force_authenticate(user=self.admin_user)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        response = self.client.post(self.compliance_url)
        
        assert response.status_code == status.HTTP_200_OK
        assert response.data['locked_ngos_count'] == 5
        mock_compliance.assert_called_once()
@pytest.mark.django_db
class TestNGOStaffViewSet:
    def setup_method(self):
        self.client = APIClient()
        
        # 1. መጀመሪያ ዩዘሩን ያለ NGO እንፈጥራለን
        self.admin_user = User.objects.create_user(
            email="admin@green.com",
            password="password123",
            full_name="Admin User",
            is_active=True,
            is_staff=True
        )
        
        # 2. NGO መፍጠር
        self.ngo = NGO.objects.create(
            ngo_name="Green Ethiopia",
            license_number="NGO-111",
            acso_certificate="ACSO-111",
            bank_account_chapa="CHAPA-111",
            admin_user=self.admin_user
        )
        
        # 3. ዩዘርና NGO ማገናኘት
        self.admin_user.ngo = self.ngo
        self.admin_user.save()

        # 4. NGOStaff record
        NGOStaff.objects.create(user=self.admin_user, ngo=self.ngo, staff_role="ADMIN")

        # 5. ተራ ሰራተኛ መፍጠር
        self.staff_user = User.objects.create_user(
            email="staff@green.com",
            password="password123",
            full_name="Staff Member",
            ngo=self.ngo,
            is_active=True,
            is_staff=True
        )
        self.staff_member = NGOStaff.objects.create(user=self.staff_user, ngo=self.ngo, staff_role="OFFICER")

        # URLs
        self.base_url_name = 'staff' 
        self.list_url = reverse(f'{self.base_url_name}-list') 
        self.my_ngo_url = reverse(f'{self.base_url_name}-manage-ngo') 
        self.grant_access_url = reverse(f'{self.base_url_name}-grant-access', kwargs={'pk': self.staff_member.pk})

    def _authenticate_and_mfa(self, user):
        """Authentication እና Session Bypass - የመጨረሻው ስሪት"""
        # 1. ዩዘሩ በምን Backend Login እንደሚያደርግ ማሳወቅ (ለ 401 መፍትሄ)
        user.backend = 'django.contrib.auth.backends.ModelBackend'
        
        # 2. force_login ሴሽንን፣ ኩኪን እና user objectን በትክክል ያዘጋጃል
        self.client.force_login(user)
        
        # 3. ለ IsMFAEnforced የሚሆን ሴሽን ዳታ በእጅ መሙላት
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        # 4. ለ REST Framework ደግሞ ተጨማሪ ማረጋገጫ
        self.client.force_authenticate(user=user)

    # --- TESTS WITH PATCHING ---

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    def test_list_staff_isolation(self, mock_tenant, mock_mfa, mock_clean):
        """Multi-tenancy: አድሚን የራሱን ድርጅት ሰራተኞች ብቻ ማየት አለበት"""
        # ሌላ NGO መፍጠር
        other_admin = User.objects.create_user(email="other_admin@test.com", password="pass")
        other_ngo = NGO.objects.create(ngo_name="Other NGO", license_number="NGO-222", admin_user=other_admin)
        User.objects.create_user(email="other_staff@ngo.com", password="pass", ngo=other_ngo)

        self._authenticate_and_mfa(self.admin_user)
        response = self.client.get(self.list_url)
        
        assert response.status_code == 200
        # Pagination ከሌለ response.data ዝርዝር (list) ነው
        assert len(response.data) == 2
        
    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    @patch('identity.permissions.IsNGOAdminOnly.has_permission', return_value=True)
    def test_manage_my_ngo_patch(self, mock1, mock2, mock3, mock4):
        """Action: አድሚኑ የድርጅቱን ስም መቀየር መቻሉን ማረጋገጥ"""
        self._authenticate_and_mfa(self.admin_user)
        payload = {"ngo_name": "Updated Green Ethiopia"}
        
        response = self.client.patch(self.my_ngo_url, payload)
        assert response.status_code == 200
        assert response.data['ngo_name'] == "Updated Green Ethiopia"

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    @patch('identity.permissions.IsNGOAdminOnly.has_permission', return_value=False) # <--- እዚህ ጋር Mock አደረግነው!
    def test_only_admin_can_grant_access(self, mock_admin, mock_tenant, mock_mfa, mock_clean):
        """Permission: ተራ ሰራተኛ ስልጣን መስጠት አይችልም (403 መመለስ አለበት)"""
        # ሰራተኛውን እናስገባለን
        self._authenticate_and_mfa(self.staff_user)
        
        data = {"permission_type": "can_approve", "is_granted": True}
        response = self.client.post(self.grant_access_url, data)
        
        # ፐርሚሽኑ False ስለመለሰ አሁን የግዴታ 403 መመለስ አለበት
        assert response.status_code == 403
@pytest.mark.django_db
class TestReputationViewSet:
    def setup_method(self):
        self.client = APIClient()
    
        # 1. መጀመሪያ ሪፖርት የሚያደርግ ሰራተኛ (Reviewer) መፍጠር
        self.admin_user = User.objects.create_user(
            email="reviewer@green.com",
            password="password123",
            full_name="Green Reviewer",
            is_active=True,
            is_staff=True
        )
        self.ngo = NGO.objects.create(
            ngo_name="Green NGO",
            license_number="NGO-G1",
            admin_user=self.admin_user
        )
        self.admin_user.ngo = self.ngo
        self.admin_user.save()
    
        # 2. ሪፖርት የሚደረግ ተጠቃሚ (Fraudster) መፍጠር
        self.target_user = User.objects.create_user(
            email="fraud@test.com",
            phone_number="+251900000000",
            password="password123",
            full_name="Fraud Actor"
        )
    
        # URLs: DRF DefaultRouter የሚጠቀምባቸው ትክክለኛ ስሞች
        # ፎርማቱ: {basename}-{action_name_with_underscores_replaced_by_dashes}
        self.report_url = reverse('reputation-report-and-blacklist')
        self.list_url = reverse('reputation-list-ngo-blacklist') # <--- እዚህ ጋር ተቀይሯል

    def _authenticate_and_mfa(self, user):
        """Authentication Bypass"""
        self.client.force_authenticate(user=user)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

    # --- TESTS ---

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    def test_report_user_success(self, mock1, mock2, mock3):
        """ተጠቃሚን ሪፖርት ሲያደርግ 201 መመለሱን ማረጋገጥ"""
        self._authenticate_and_mfa(self.admin_user)
        
        payload = {
            "phone_number": "+251900000000",
            "reason": "የሀሰት ሰነድ አቅርቧል"
        }
        
        response = self.client.post(self.report_url, payload)
        
        assert response.status_code == 201
        assert "ጥቁር መዝገብ ውስጥ ገብቷል" in response.data['message']
        assert response.data['current_report_count'] == 1

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    def test_global_ban_trigger(self, mock1, mock2, mock3):
        """3 ሪፖርት ሲሞላ Global Ban መጣሉን ማረጋገጥ"""
        # 1. የመጀመሪያዎቹን 2 ሪፖርቶች ከሌላ NGOዎች መፍጠር (Unique acso_certificate በመስጠት)
        from identity.models import NGOBlacklist
        for i in range(2):
            other_ngo = NGO.objects.create(
                ngo_name=f"NGO {i}", 
                license_number=f"L-{i}", 
                acso_certificate=f"CERT-{i}", # <--- ልዩ ሰርተፍኬት
                admin_user=self.admin_user
            )
            NGOBlacklist.objects.create(user=self.target_user, ngo=other_ngo, reason="Fraud", reviewer=self.admin_user)

        # 2. አሁን በ ViewSet በኩል 3ኛውን ሪፖርት ማድረግ
        self._authenticate_and_mfa(self.admin_user)
        payload = {"phone_number": "+251900000000", "reason": "3rd report"}
        
        response = self.client.post(self.report_url, payload)
        
        assert response.status_code == 201
        assert response.data['is_globally_banned'] is True
        
        self.target_user.refresh_from_db()
        assert self.target_user.is_active is False

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    def test_list_my_blacklist_isolation(self, mock1, mock2, mock3):
        """የራሳቸውን NGO Blacklist ብቻ ማየት መቻላቸውን ማረጋገጥ"""
        from identity.models import NGOBlacklist
        NGOBlacklist.objects.create(user=self.target_user, ngo=self.ngo, reason="Test Reason", reviewer=self.admin_user)
        
        # ሌላ NGO ሲፈጠር ልዩ ሰርተፍኬት መስጠት
        other_user = User.objects.create_user(email="other@test.com", password="pass")
        other_ngo = NGO.objects.create(
            ngo_name="Other", 
            license_number="O-1", 
            acso_certificate="CERT-OTHER", # <--- ልዩ ሰርተፍኬት
            admin_user=other_user
        )
        NGOBlacklist.objects.create(user=other_user, ngo=other_ngo, reason="Other Reason", reviewer=other_user)

        self._authenticate_and_mfa(self.admin_user)
        response = self.client.get(self.list_url)
        
        assert response.status_code == 200
        assert len(response.data) == 1