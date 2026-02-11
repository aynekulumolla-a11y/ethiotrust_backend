from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from core.models import TimeStampedModel, ActivatableModel, UUIDModel
from .managers import MyManager

class User(AbstractBaseUser, PermissionsMixin, TimeStampedModel, ActivatableModel, UUIDModel):
    """
    USER Table - Section 3.4.2.1 (Unified Identity & Access Management)
    Represents Donors, Campaigners, NGO Admins, and NGO Staff.
    Implementation includes Fayda-Anchored JWT logic and Trust Level thresholds.
    """

    # --- Primary Key ---
    user_id = models.BigAutoField(primary_key=True)

    # --- Identity Fields (Section 3.4.2.1) ---
    full_name = models.CharField(
        max_length=255, 
        help_text="Legal name must match Fayda ID records for Level 2."
    )
    phone_number = models.CharField(
        max_length=15, 
        unique=True, 
        null=True, 
        blank=True,
        help_text="Primary login for local users (linked to Telebirr/CBE-Birr)."
    )
    email = models.EmailField(
        max_length=100, 
        unique=True, 
        null=True, 
        blank=True,
        help_text="Required for NGO accounts and Social Auth users."
    )

    # --- Authentication Metadata ---
    AUTH_PROVIDERS = [
        ('local', 'Local'),
        ('google', 'Google'),
        ('facebook', 'Facebook'),
    ]
    auth_provider = models.CharField(
        max_length=20, 
        choices=AUTH_PROVIDERS, 
        default='local'
    )
    social_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    # --- Trust Levels & Verification (Section 1.4 & 5.1.2) ---
    TRUST_LEVEL_CHOICES = [
        (1, 'Level 1: Basic (Small Donations)'),
        (2, 'Level 2: Verified (Campaigns & High-Value Transactions)'),
    ]
    trust_level = models.SmallIntegerField(
        choices=TRUST_LEVEL_CHOICES, 
        default=1,
        help_text="Level 2 is mandatory for campaign creation and threshold-exceeding donations."
    )
    
    fayda_status = models.BooleanField(
        default=False, 
        help_text="Flag indicating successful National ID API verification."
    )

    # --- System Access & Security ---
    is_staff = models.BooleanField(
        default=False, 
        help_text="Access flag for NGO Admins and Staff dashboards."
    )
    is_superuser = models.BooleanField(
        default=False, 
        help_text="Platform Owner (EthioTrust) with global access."
    )
    mfa_enabled = models.BooleanField(
        default=False, 
        help_text="Extra security layer (Mandatory for NGO accounts)."
    )

    # --- Institutional Linkage (Section 3.4.2.1 Implementation Logic) ---
    # NGO linkage is handled here, but granular permissions are in NGO_STAFF table.
    # Note: 'NGO' model must be defined before migrations can run.
    ngo = models.ForeignKey(
        'NGO', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='associated_users',
        help_text="The organization the user belongs to (if NGO staff)."
    )

    # --- Manager ---
    objects = MyManager()

    # --- Configuration ---
    USERNAME_FIELD = 'phone_number' # Login identity
    REQUIRED_FIELDS = ['full_name', 'email']

    class Meta:
        db_table = 'USER' # Enforcing table name from Section 3.4.2.1
        verbose_name = 'User'
        verbose_name_plural = 'Users'

    def __str__(self):
        return f"{self.full_name} ({self.phone_number or self.email})"