import pytest
from identity.models import User, NGO
from campaigns.models import CampaignCategory, CategoryRequirement
from django.utils import timezone
from datetime import timedelta

@pytest.fixture
def test_user(db):
    return User.objects.create_user(email="test@ethiotrust.com", password="password123", full_name="Test User")

@pytest.fixture
def test_ngo(test_user):
    return NGO.objects.create(
        ngo_name="Ethio Relief", 
        license_number="NGO-001", 
        admin_user=test_user,
        acso_certificate="ACSO-123"
    )

@pytest.fixture
def medical_category(db):
    return CampaignCategory.objects.create(name="Medical", description="Health support")