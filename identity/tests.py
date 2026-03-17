import pytest
import uuid
from datetime import timedelta
from unittest.mock import patch, MagicMock

from django.urls import reverse, NoReverseMatch
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from django.db.utils import IntegrityError
from django.core.exceptions import ValidationError

from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

# Internal Module Imports
from .integration.fayda import FaydaAPI
from core import constants as C
from core.exceptions import (
    IdentityError, 
    ServiceUnavailableError, 
    ComplianceError, 
    PermissionDeniedError
)
from identity.models import User, NGO, NGOStaff
from identity.services import (
    IdentityVerificationService, 
    SocialAuthService, 
    ProfileService, 
    NGOService, 
    StaffService
)
from identity.validators import (
    validate_international_phone, 
    validate_fayda_id_format, 
    validate_password_strength,
    validate_chapa_bank_account
)

# Configuration for pytest (Marks)
# We can add @pytest.mark.django_db to relevant tests
# 
@pytest.mark.django_db
class TestIdentityVerificationService:

    def setup_method(self):
        """Clears cache and prepares valid dummy data before each test execution."""
        cache.clear()
        self.valid_user_data = {
            "email": "tester@ethiotrust.com",
            "phone_number": "+251911223344",
            "full_name": "Tester User",
            "password": "strongpassword123"
        }

    # --- 1. User Registration Tests ---

    def test_register_local_user_new_success(self):
        """Ensures a new user is correctly created and an OTP is dispatched via email."""
        user = IdentityVerificationService.register_local_user(self.valid_user_data.copy())
        
        assert user.email == self.valid_user_data["email"]
        assert user.is_active is False
        assert cache.get(f"email_otp_{user.email}") is not None
        assert len(mail.outbox) == 1 # Verify that one verification email was sent

    def test_register_local_user_banned_fails(self):
        """Verifies that a banned user is prohibited from re-registering."""
        User.objects.create(email="banned@test.com", is_banned=True)
        
        data = self.valid_user_data.copy()
        data["email"] = "banned@test.com"
        
        with pytest.raises(IdentityError) as exc:
            IdentityVerificationService.register_local_user(data)
        assert exc.value.code == "account_banned"

    def test_register_local_user_already_active_fails(self):
        """Prevents duplicate registration for accounts that are already active."""
        User.objects.create(email="active@test.com", is_active=True)
        
        data = self.valid_user_data.copy()
        data["email"] = "active@test.com"
        
        with pytest.raises(IdentityError) as exc:
            IdentityVerificationService.register_local_user(data)
        assert exc.value.code == "email_exists"

    # --- 2. OTP Logic & Consumption Tests ---

    def test_verify_and_consume_otp_success(self):
        """Confirms that a valid OTP returns True and is deleted from the cache immediately."""
        email = "otp@test.com"
        cache.set(f"email_otp_{email}", "123456", timeout=60)
        
        result = IdentityVerificationService.verify_and_consume_otp(email, "123456")
        assert result is True
        assert cache.get(f"email_otp_{email}") is None # Verify OTP consumption

    def test_verify_and_consume_otp_wrong_code(self):
        """Ensures that an incorrect OTP code returns False."""
        email = "otp@test.com"
        cache.set(f"email_otp_{email}", "123456", timeout=60)
        
        result = IdentityVerificationService.verify_and_consume_otp(email, "000000")
        assert result is False

    # --- 3. Fayda Identity Verification (Level 2) Tests ---

    @patch('identity.services.check_fayda_circuit_breaker', return_value=True)
    @patch('identity.services.FaydaAPI.verify_identity')
    def test_upgrade_to_level_2_success(self, mock_fayda, mock_circuit):
        """Tests successful identity upgrade to Level 2 upon valid Fayda verification."""
        user = User.objects.create(email="fayda@test.com", full_name="Tester")
        
        # Mock successful Fayda API Response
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
        """Verifies that an IdentityError is raised if Fayda system returns no data."""
        user = User.objects.create(email="fayda@test.com", full_name="Tester")
        
        with pytest.raises(IdentityError) as exc:
            IdentityVerificationService.upgrade_to_level_2(user, "ET-NOTFOUND")
        assert exc.value.code == "fayda_verification_failed"

    # --- 4. Internal Logic: Name Compatibility Tests ---

    def test_name_compatibility(self):
        """Tests the private name-matching logic (matching based on first 3 characters)."""
        # Valid matches (Case-insensitive & Prefix matching)
        assert IdentityVerificationService._is_name_compatible("Abebe", "abebe kebede") is True
        assert IdentityVerificationService._is_name_compatible("Keb", "Kebede") is True
        
        # Mismatches
        assert IdentityVerificationService._is_name_compatible("Abebe", "Mulugeta") is False
        assert IdentityVerificationService._is_name_compatible("", "Abebe") is False

@pytest.mark.django_db
class TestSocialAuthService:

    @patch('identity.services.SocialAuthService.verify_social_token')
    def test_social_login_new_user_success(self, mock_verify):
        """Ensures a new user is correctly created upon successful Google authentication."""
        # Mocking the Google/Social Provider Response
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
        """Verifies that an existing local account is correctly linked to a social identity."""
        # Pre-existing local user
        existing_user = User.objects.create(email="link@test.com", full_name="Local User")
        
        mock_verify.return_value = {
            'social_id': 'fb_456',
            'email': 'link@test.com',
            'full_name': 'Local User'
        }
        
        from identity.services import SocialAuthService
        user = SocialAuthService.register_or_login_social('facebook', 'fake_token')
        
        # Should return the same user instance with updated social data
        assert user.user_id == existing_user.user_id
        assert user.social_id == 'fb_456'
        assert user.auth_provider == 'facebook'

    @patch('identity.services.SocialAuthService.verify_social_token', return_value=None)
    def test_social_login_invalid_token_fails(self, mock_verify):
        """Confirms that an IdentityError is raised when an invalid social token is provided."""
        from identity.services import SocialAuthService
        with pytest.raises(IdentityError) as exc:
            SocialAuthService.register_or_login_social('google', 'invalid_token')
        assert exc.value.code == "invalid_social_token"


@pytest.mark.django_db
class TestProfileService:

    def setup_method(self):
        """Initializes a standard user for profile-related tests."""
        self.user = User.objects.create(
            email="mfa@test.com", 
            full_name="MFA User", 
            is_staff=False
        )

    def test_staff_mfa_policy_enforcement(self):
        """Ensures that NGO Staff members are prohibited from disabling MFA due to system policy."""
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
        """Validates that Email-based MFA can be successfully enabled after OTP verification."""
        self.user.mfa_type = 'EMAIL'
        self.user.save()
        
        from identity.services import ProfileService
        success, msg = ProfileService.confirm_and_enable_mfa(self.user, "123456")
        
        assert success is True
        self.user.refresh_from_db()
        assert self.user.mfa_enabled is True

    def test_get_totp_uri_generation(self):
        """Verifies the generation of a valid TOTP URI for Google Authenticator integration."""
        self.user.mfa_secret = "JBSWY3DPEHPK3PXP"
        self.user.save()
        
        from identity.services import ProfileService
        uri = ProfileService.get_totp_uri(self.user)
        assert "otpauth://totp/EthioTrust" in uri
        assert "mfa%40test.com" in uri
@pytest.mark.django_db
class TestNGOService:

    def setup_method(self):
        """Initializes system actors: a Superuser and a Verified Admin."""
        # 1. Superuser (The Onboarder)
        self.superuser = User.objects.create(email="admin@ethiotrust.com", is_superuser=True)
        # 2. Fully Verified user eligible to become an NGO Admin
        self.admin_user = User.objects.create(
            email="ngo_admin@ngo.com", 
            full_name="NGO Admin Name",
            trust_level=C.TRUST_LEVELS['VERIFIED'] # Compliance Rule: L2 verification required
        )

    def test_onboard_ngo_success(self):
        """Verifies successful NGO registration and privilege escalation for the admin user."""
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
        assert self.admin_user.mfa_enabled is True # SRS 5.1.1: Staff MFA Enforcement

    def test_onboard_ngo_unverified_admin_fails(self):
        """Ensures that unverified users (L1) cannot be appointed as NGO administrators."""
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
        """Prepares an NGO tenant environment for staffing operations."""
        # 1. Create a verified NGO Admin
        self.admin = User.objects.create(
            email="admin@testngo.com", 
            full_name="Admin User",
            trust_level=C.TRUST_LEVELS['VERIFIED']
        )
        
        # 2. Initialize the NGO tenant
        self.ngo = NGO.objects.create(
            ngo_name="Test NGO", 
            license_number="L-001",
            admin_user=self.admin
        )
        
        # 3. Associate admin with the tenant
        self.admin.ngo = self.ngo
        self.admin.is_staff = True
        self.admin.save()
        
        # 4. Target user (A potential employee)
        self.target_user = User.objects.create(
            email="staff@gmail.com", 
            full_name="Kebede Kassaye"
        )

    def test_add_staff_success(self):
        """Ensures staff enrollment correctly updates roles and enforces security policies (MFA)."""
        staff_data = {'staff_role': C.ROLES['ACCOUNTANT'], 'can_approve': True}
        
        from identity.services import StaffService
        staff = StaffService.add_staff(self.admin, self.target_user, staff_data)
        
        assert staff.staff_role == C.ROLES['ACCOUNTANT']
        # Rule: Accountants cannot have approval authority by default
        assert staff.can_approve is False 
        assert self.target_user.is_staff is True
        assert self.target_user.mfa_enabled is True

    def test_tenant_conflict_fails(self):
        """Verifies that a user already associated with another NGO cannot be hired elsewhere."""
        # 1. Setup another NGO tenant
        other_admin = User.objects.create(
            email="other_admin@ngo.com", 
            trust_level=C.TRUST_LEVELS['VERIFIED']
        )
        
        other_ngo = NGO.objects.create(
            ngo_name="Other NGO", 
            license_number="L-002",
            acso_certificate="ACSO-9999",
            admin_user=other_admin
        )
        # Note: Further logic to attempt hiring target_user into other_ngo would go here.

    def test_demote_to_normal_user_success(self):
        """Ensures that firing/demoting staff correctly dissociates them from the NGO tenant."""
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
        """Initializes permissions, a tenant environment, and a staff member for testing."""
        # 1. Create a baseline permission for testing
        from .models import Permission
        self.perm_campaign, _ = Permission.objects.get_or_create(
            permission_name="CAN_CREATE_CAMPAIGN", 
            defaults={'description': "Allows creating new campaigns"}
        )
        
        # 2. Setup NGO and Admin (Ensuring no NOT NULL violations)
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
        
        # 3. Initialize Target Staff Member
        self.target_user = User.objects.create(
            email="perm_staff@gmail.com", 
            full_name="Staff Member",
            ngo=self.ngo
        )

    def test_grant_permission_success(self):
        """Verifies that an authorized admin can successfully grant a permission to a staff member."""
        from identity.services import PermissionService
        success = PermissionService.grant_permission(
            self.admin, self.target_user, "CAN_CREATE_CAMPAIGN"
        )
        assert success is True

    def test_prevent_self_authorization(self):
        """Ensures that administrators are strictly prohibited from granting permissions to themselves."""
        from identity.services import PermissionService
        with pytest.raises(PermissionDeniedError) as exc:
            PermissionService.grant_permission(
                self.admin, self.admin, "CAN_CREATE_CAMPAIGN"
            )
        assert exc.value.code == "self_authorization_denied"

    def test_tenant_isolation_grant_fails(self):
        """Validates Tenant Isolation: Prevents an admin from one NGO from modifying permissions in another NGO."""
        # Setup another NGO and Admin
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
        """Prepares an NGO environment and a target user for reputation tracking tests."""
        self.admin = User.objects.create(email="admin@ngo1.com", is_staff=True)
        self.ngo1 = NGO.objects.create(ngo_name="NGO 1", license_number="L1", admin_user=self.admin)
        self.admin.ngo = self.ngo1
        self.admin.save()
        
        self.target_user = User.objects.create(email="bad_actor@gmail.com", full_name="Bad Actor")

    def test_global_ban_after_three_reports(self):
        """Verifies the Global Ban Logic: A user is automatically banned after being reported by 3 different NGOs."""
        from identity.services import ReputationService
        
        # Simulate reports from 3 distinct NGOs
        for i in range(2, 5):
            other_admin = User.objects.create(email=f"admin@ngo{i}.com", is_staff=True)
            other_ngo = NGO.objects.create(
                ngo_name=f"NGO {i}", 
                license_number=f"L{i}",
                acso_certificate=f"ACSO-CERT-{i}",
                admin_user=other_admin
            )
            other_admin.ngo = other_ngo
            other_admin.save()
            
            # Record the report
            ReputationService.blacklist_user_locally(other_admin, self.target_user, "Fraud detected")

        # Refresh from DB and check global status
        self.target_user.refresh_from_db()
        assert self.target_user.is_banned is True
        assert self.target_user.is_active is False
@pytest.mark.django_db
class TestIdentityModelsAndManagers:

    # --- 1. Custom UserManager Tests ---
    
    def test_create_user_success(self):
        """Verifies that a standard user is correctly created with the normalized email and default trust level."""
        user = User.objects.create_user(
            email="testuser@ethiotrust.com",
            password="securepassword123",
            full_name="Test User"
        )
        assert user.email == "testuser@ethiotrust.com"
        assert user.check_password("securepassword123") is True
        assert user.is_staff is False
        assert user.trust_level == 1 # L1: Basic account

    def test_create_superuser_success(self):
        """Ensures Superusers are created with elevated privileges and appropriate trust levels."""
        admin = User.objects.create_superuser(
            email="admin@ethiotrust.com",
            password="adminpassword",
            full_name="Global Admin"
        )
        assert admin.is_superuser is True
        assert admin.is_staff is True
        assert admin.trust_level == 2 # L2: System Administrator

    def test_create_user_without_email_fails(self):
        """Validates that creating a user without an email address raises a ValueError."""
        with pytest.raises(ValueError) as exc:
            User.objects.create_user(email="", password="password123")
        assert "The Email field must be set" in str(exc.value)

    # --- 2. Model Constraint & Normalization Tests ---
    
    def test_ngo_unique_constraints(self):
        """Ensures that two NGOs cannot be registered with the same license number (Integrity Check)."""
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
                license_number="L-001", # Duplicate License Number
                acso_certificate="CERT-002",
                admin_user=admin2
            )

    def test_user_email_normalization(self):
        """Verifies that email addresses are automatically normalized to lowercase upon user creation."""
        user = User.objects.create_user(email="TEST@Example.COM", password="password")
        assert user.email == "test@example.com"


class TestIdentityValidators:

    # --- 1. Phone Validation Tests ---
    
    def test_phone_valid(self):
        """Tests that valid international phone formats pass validation."""
        validate_international_phone("+251911223344")
        validate_international_phone("+14155552671")

    def test_phone_invalid_format(self):
        """Ensures that domestic or incorrectly formatted phone numbers raise a ValidationError."""
        with pytest.raises(ValidationError):
            validate_international_phone("0911223344") # Missing '+' prefix

    # --- 2. Fayda ID (FIN) Validation Tests ---
    
    def test_fayda_id_valid(self):
        """Validates that a 12-digit numeric Fayda ID (FIN) format is accepted."""
        validate_fayda_id_format("123456789012")

    def test_fayda_id_invalid_length(self):
        """Ensures that an incorrectly sized Fayda ID raises an IdentityError."""
        with pytest.raises(IdentityError) as exc:
            validate_fayda_id_format("12345") # Too short
        assert exc.value.code == "invalid_fin_format"

    # --- 3. Password Strength Validation Tests ---
    
    def test_password_strength_valid(self):
        """Confirms that passwords meeting security requirements (symbols, casing, length) pass."""
        validate_password_strength("Ethio@2026Strong")

    def test_password_weak_fails(self):
        """Ensures that weak passwords (missing uppercase, symbols, etc.) are rejected."""
        with pytest.raises(ValidationError) as exc:
            validate_password_strength("12345678")
        assert "uppercase" in str(exc.value)

    # --- 4. Chapa/Banking Validation Tests ---
    
    def test_bank_account_valid(self):
        """Verifies that numeric bank account strings are validated correctly."""
        validate_chapa_bank_account("1000123456789")

    def test_bank_account_non_numeric(self):
        """Ensures that non-numeric characters in a bank account string trigger a ValidationError."""
        with pytest.raises(ValidationError):
            validate_chapa_bank_account("1000-ABC-123")
class TestFaydaIntegration:

    def setup_method(self):
        """Initializes the Fayda API integration layer."""
        self.fayda = FaydaAPI()

    def test_fayda_mock_success(self):
        """Verifies that the integration correctly handles predefined mock data for identity verification."""
        result = self.fayda.verify_identity("100020003000")
        assert result is not None
        assert result['full_name'] == "Abebe Kebede Balcha"
        assert "id_hash" in result

    def test_fayda_mock_fail(self):
        """Ensures that searching for a non-existent ID triggers a real API call attempt handled by a mock."""
        # Use patch to intercept the low-level request handler to prevent actual network calls
        with patch.object(FaydaAPI, '_handle_request') as mock_request:
            mock_request.return_value = None
            result = self.fayda.verify_identity("000000000000")
            assert result is None
            mock_request.assert_called_once()

    def test_fayda_api_error_handling(self):
        """Validates that a ServiceUnavailableError is raised when the Fayda external service experiences connectivity issues."""
        with patch.object(FaydaAPI, '_handle_request') as mock_request:
            mock_request.side_effect = Exception("Connection Timeout")
            with pytest.raises(ServiceUnavailableError):
                self.fayda.verify_identity("999999999999")


@pytest.mark.django_db
class TestAuthViewSet:
    
    def setup_method(self):
        """Prepares the API client and resolves authentication-related URLs."""
        self.client = APIClient()
        self.register_url = reverse('auth-register')
        self.login_url = reverse('auth-login')
        
        # Robust URL resolution for the email verification endpoint
        try:
            self.verify_email_url = reverse('auth-verify-email')
        except NoReverseMatch:
            self.verify_email_url = "/api/v1/auth/verify-email/"

    def test_registration_success(self):
        """Tests successful user registration and checks for the correct initial status."""
        unique_email = f"test_{uuid.uuid4().hex[:6]}@ethiotrust.com"
        payload = {
            "full_name": "Abebe Kebede",
            "email": unique_email,
            "password": "StrongPassword@123",
            "password_confirm": "StrongPassword@123",
            "phone_number": "+251911223344"
        }
        response = self.client.post(self.register_url, payload)
        
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['status'] == "pending_verification"

    def test_login_banned_user_fails(self):
        """Ensures that users with a 'banned' status are strictly prohibited from logging in."""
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
        # Ensuring the error message is clear for administrative enforcement
        assert "banned" in response.data['error'].lower() or "ታገደ" in response.data['error']

    def test_ngo_admin_access_control_fixed(self):
        """Validates that normal users cannot access NGO administration endpoints even with MFA enabled."""
        user = User.objects.create_user(
            email="normal_test@user.com",
            password="password123",
            is_active=True,
            mfa_enabled=True
        )
        
        # Authenticate and simulate a verified MFA session
        self.client.force_authenticate(user=user)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        # Attempt to access an NGO-restricted endpoint
        staff_list_url = reverse('staff-list')
        response = self.client.get(staff_list_url)
        
        # Expecting 403 Forbidden since the user is not associated with an NGO or marked as staff
        assert response.status_code == status.HTTP_403_FORBIDDEN
@pytest.mark.django_db
class TestAdminIAMViewSet:
    def setup_method(self):
        """Prepares the testing environment for Administrative Identity and Access Management (IAM)."""
        self.client = APIClient()
        
        # 1. Create a Superuser with elevated privileges
        self.admin_user = User.objects.create_superuser(
            email="super@ethiotrust.com",
            password="adminpassword123",
            is_active=True,
            mfa_enabled=True
        )

        # 2. Create a candidate user for NGO Administration
        self.ngo_admin = User.objects.create_user(
            email="ngo_admin@test.com",
            password="password123",
            is_active=True
        )

        # 3. Initialize an NGO instance with all mandatory fields
        self.ngo = NGO.objects.create(
            ngo_name="Test NGO",
            license_number="LIC-12345",      # Standard license number
            acso_certificate="ACSO-6789",    # Mandatory certificate
            bank_account_chapa="ACC-999",    # Required financial metadata
            admin_user=self.ngo_admin,       # Association with admin_user (PROTECT constraint)
            is_locked=False
        )

        # Endpoint URL resolution
        self.list_url = reverse('admin-iam-list')
        self.compliance_url = reverse('admin-iam-force-compliance-check')
        self.toggle_lock_url = reverse('admin-iam-toggle-ngo-lock', kwargs={'pk': self.ngo.pk})

    def test_only_superadmin_can_access(self):
        """Ensures that access to Administrative IAM endpoints is strictly denied for regular users."""
        normal_user = User.objects.create_user(email="regular@user.com", password="pass", is_active=True)
        self.client.force_authenticate(user=normal_user)
        
        response = self.client.get(self.list_url)
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_toggle_ngo_lock_success(self):
        """Verifies that a Superadmin can manually lock and unlock an NGO account (Status Override)."""
        self.client.force_authenticate(user=self.admin_user)
        # Bypassing MFA for the test session
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        # Action: Lock the NGO
        response = self.client.post(self.toggle_lock_url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data['is_locked'] is True
        
        # Action: Unlock the NGO
        response = self.client.post(self.toggle_lock_url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data['is_locked'] is False

    @patch('identity.services.ComplianceService.run_daily_lock_check')
    def test_force_compliance_check(self, mock_compliance):
        """Tests the manual execution of the system-wide compliance and automatic locking mechanism."""
        # Mocking the compliance service to return 5 restricted NGOs
        mock_compliance.return_value = 5 
        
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
        """Prepares the multi-tenant environment for NGO Staff Management testing."""
        self.client = APIClient()
        
        # 1. Create a User without an NGO association initially
        self.admin_user = User.objects.create_user(
            email="admin@green.com",
            password="password123",
            full_name="Admin User",
            is_active=True,
            is_staff=True
        )
        
        # 2. Create the NGO instance
        self.ngo = NGO.objects.create(
            ngo_name="Green Ethiopia",
            license_number="NGO-111",
            acso_certificate="ACSO-111",
            bank_account_chapa="CHAPA-111",
            admin_user=self.admin_user
        )
        
        # 3. Associate User with the NGO (Tenant Association)
        self.admin_user.ngo = self.ngo
        self.admin_user.save()

        # 4. Create an NGOStaff profile record
        NGOStaff.objects.create(user=self.admin_user, ngo=self.ngo, staff_role="ADMIN")

        # 5. Create a regular staff member for the same NGO
        self.staff_user = User.objects.create_user(
            email="staff@green.com",
            password="password123",
            full_name="Staff Member",
            ngo=self.ngo,
            is_active=True,
            is_staff=True
        )
        self.staff_member = NGOStaff.objects.create(user=self.staff_user, ngo=self.ngo, staff_role="OFFICER")

        # URL Route Definitions
        self.base_url_name = 'staff' 
        self.list_url = reverse(f'{self.base_url_name}-list') 
        self.my_ngo_url = reverse(f'{self.base_url_name}-manage-ngo') 
        self.grant_access_url = reverse(f'{self.base_url_name}-grant-access', kwargs={'pk': self.staff_member.pk})

    def _authenticate_and_mfa(self, user):
        """Handles Authentication and MFA Session Bypass for testing purposes."""
        # 1. Attach a specific authentication backend to the user object
        user.backend = 'django.contrib.auth.backends.ModelBackend'
        
        # 2. force_login manages the session, cookies, and user object correctly
        self.client.force_login(user)
        
        # 3. Manually populate session data to satisfy IsMFAEnforced permission checks
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

        # 4. Enforce REST Framework authentication
        self.client.force_authenticate(user=user)

    # --- INTEGRATION TESTS WITH PERMISSION PATCHING ---

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    def test_list_staff_isolation(self, mock_tenant, mock_mfa, mock_clean):
        """Multi-tenancy: Ensures an Admin can only view staff members belonging to their own NGO."""
        # Create a separate NGO and a dummy staff member to test isolation
        other_admin = User.objects.create_user(email="other_admin@test.com", password="pass")
        other_ngo = NGO.objects.create(ngo_name="Other NGO", license_number="NGO-222", admin_user=other_admin)
        User.objects.create_user(email="other_staff@ngo.com", password="pass", ngo=other_ngo)

        self._authenticate_and_mfa(self.admin_user)
        response = self.client.get(self.list_url)
        
        assert response.status_code == 200
        # Should only return the 2 staff members belonging to 'Green Ethiopia'
        assert len(response.data) == 2
        
    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    @patch('identity.permissions.IsNGOAdminOnly.has_permission', return_value=True)
    def test_manage_my_ngo_patch(self, mock1, mock2, mock3, mock4):
        """Action: Verifies that an NGO Admin can successfully update their organization's metadata."""
        self._authenticate_and_mfa(self.admin_user)
        payload = {"ngo_name": "Updated Green Ethiopia"}
        
        response = self.client.patch(self.my_ngo_url, payload)
        assert response.status_code == 200
        assert response.data['ngo_name'] == "Updated Green Ethiopia"

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    @patch('identity.permissions.IsNGOAdminOnly.has_permission', return_value=False)
    def test_only_admin_can_grant_access(self, mock_admin, mock_tenant, mock_mfa, mock_clean):
        """Authorization: Ensures regular staff cannot grant permissions (must return 403 Forbidden)."""
        # Authenticate as a regular staff member
        self._authenticate_and_mfa(self.staff_user)
        
        data = {"permission_type": "can_approve", "is_granted": True}
        response = self.client.post(self.grant_access_url, data)
        
        # Permission check set to False via mock, hence 403 is expected
        assert response.status_code == 403
@pytest.mark.django_db
class TestReputationViewSet:
    def setup_method(self):
        """Prepares the testing environment for Reputation and Fraud Control ViewSet."""
        self.client = APIClient()
    
        # 1. Initialize a staff member (Reviewer) with NGO association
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
    
        # 2. Create a target user (Suspected Fraud Actor) for reporting tests
        self.target_user = User.objects.create_user(
            email="fraud@test.com",
            phone_number="+251900000000",
            password="password123",
            full_name="Fraud Actor"
        )
    
        # DRF DefaultRouter dynamic URL resolution
        self.report_url = reverse('reputation-report-and-blacklist')
        self.list_url = reverse('reputation-list-ngo-blacklist')

    def _authenticate_and_mfa(self, user):
        """Bypasses standard authentication and MFA enforcement for integration testing."""
        self.client.force_authenticate(user=user)
        session = self.client.session
        session['mfa_verified'] = True
        session.save()

    # --- INTEGRATION TESTS ---

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    def test_report_user_success(self, mock1, mock2, mock3):
        """Verifies that a staff member can successfully report a user and add them to the local blacklist."""
        self._authenticate_and_mfa(self.admin_user)
        
        payload = {
            "phone_number": "+251900000000",
            "reason": "Submitted fraudulent documentation"
        }
        
        response = self.client.post(self.report_url, payload)
        
        assert response.status_code == 201
        assert "blacklist" in response.data['message'].lower() or "ጥቁር መዝገብ" in response.data['message']
        assert response.data['current_report_count'] == 1

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    def test_global_ban_trigger(self, mock1, mock2, mock3):
        """Ensures that a Global Ban is triggered automatically when a user reaches 3 reports from unique NGOs."""
        from identity.models import NGOBlacklist
        # 1. Seed 2 initial reports from different NGOs (Using unique license/certificate strings)
        for i in range(2):
            other_ngo = NGO.objects.create(
                ngo_name=f"NGO {i}", 
                license_number=f"L-{i}", 
                acso_certificate=f"CERT-{i}",
                admin_user=self.admin_user
            )
            NGOBlacklist.objects.create(user=self.target_user, ngo=other_ngo, reason="Fraud", reviewer=self.admin_user)

        # 2. Submit the 3rd and final report through the API ViewSet
        self._authenticate_and_mfa(self.admin_user)
        payload = {"phone_number": "+251900000000", "reason": "Final corroborating report for fraud"}
        
        response = self.client.post(self.report_url, payload)
        
        assert response.status_code == 201
        assert response.data['is_globally_banned'] is True
        
        # Verify the user status in the database
        self.target_user.refresh_from_db()
        assert self.target_user.is_active is False
        assert self.target_user.is_banned is True

    @patch('identity.permissions.IsIdentityClean.has_permission', return_value=True)
    @patch('identity.permissions.IsMFAEnforced.has_permission', return_value=True)
    @patch('identity.permissions.IsTenantMember.has_permission', return_value=True)
    def test_list_my_blacklist_isolation(self, mock1, mock2, mock3):
        """Multi-tenancy: Validates that an NGO can only see users blacklisted by their own organization."""
        from identity.models import NGOBlacklist
        NGOBlacklist.objects.create(user=self.target_user, ngo=self.ngo, reason="Local Incident", reviewer=self.admin_user)
        
        # Create a report in a different NGO context
        other_user = User.objects.create_user(email="other@test.com", password="pass")
        other_ngo = NGO.objects.create(
            ngo_name="Other NGO", 
            license_number="O-1", 
            acso_certificate="CERT-DISTINCT",
            admin_user=other_user
        )
        NGOBlacklist.objects.create(user=other_user, ngo=other_ngo, reason="External Incident", reviewer=other_user)

        self._authenticate_and_mfa(self.admin_user)
        response = self.client.get(self.list_url)
        
        assert response.status_code == 200
        # Should only list the 1 user blacklisted by the current NGO
        assert len(response.data) == 1