from django.db import models
from django.contrib.auth.models import AbstractUser
from core.models import BaseModel

class User(AbstractUser, BaseModel):
    """
    3.4.2.1 Entity: USER
    EthioTrust platform ka core identity repository. 
    Ye Unified Identity Management (FR-1.1) aur progressive KYC ko support karta hai.
    """

    # phone_number: Level 1 SMS verification ke liye primary identifier.
    # Constraints: UNIQUE, NOT NULL
    phone_number = models.CharField(
        max_length=15, 
        unique=True, 
        null=False, 
        blank=False,
        help_text="Primary identifier for Level 1 SMS verification."
    )

    # email: Secure notifications aur MFA ke liye upyog hota hai.
    # Constraints: UNIQUE, NOT NULL
    email = models.EmailField(
        max_length=100, 
        unique=True, 
        null=False, 
        blank=False,
        help_text="Used for secure notifications and MFA."
    )

    # trust_level: ENUM ('1', '2', '3')
    # Level 1: Registered, Level 2: Donor, Level 3: Verified Campaigner.
    class TrustLevel(models.TextChoices):
        LEVEL_1 = '1', 'Registered'
        LEVEL_2 = '2', 'Donor'
        LEVEL_3 = '3', 'Verified Campaigner'

    trust_level = models.CharField(
        max_length=1,
        choices=TrustLevel.choices,
        default=TrustLevel.LEVEL_1,
        help_text="KYC Levels: 1 (Basic), 2 (Donor), 3 (Verified Campaigner)"
    )

    # fayda_status: National ID integration ki safalta darshata hai.
    # Constraints: Default FALSE
    fayda_status = models.BooleanField(
        default=False,
        help_text="High-integrity flag indicating successful National ID (Fayda) integration."
    )

    # Django authentication configuration
    # Hum email ko hi login username ke roop mein set kar rahe hain (Modern practice).
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username', 'phone_number']

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"
        # Database table name as per logical design
        db_table = 'users'

    def __str__(self):
        return f"{self.email} - Level {self.trust_level}"
    # 3.4.2.2 Entity: NGO
class NGO(BaseModel):
    """
    The NGO table represents the legal and institutional entities registered on the platform.
    It is designed for Multi-Tenant Data Isolation (FR-1.5) and handles the 
    30-Day PoD Compliance Hard-Lock (FR-2.4) logic.
    """

    # admin_user_id: Links the NGO to its legal representative (Head Admin).
    # Constraints: FK (USER.user_id), NOT NULL, PROTECT
    admin_user = models.ForeignKey(
        User, 
        on_delete=models.PROTECT, 
        related_name='managed_ngos',
        db_column='admin_user_id',
        help_text="Links the NGO to its legal representative (Head Admin)."
    )

    # ngo_name: Official registered name of the NGO.
    # Constraints: VARCHAR(150), NOT NULL
    ngo_name = models.CharField(
        max_length=150, 
        null=False, 
        blank=False,
        help_text="Official registered name of the NGO."
    )

    # license_number: The trade/operating license number for verification.
    # Constraints: VARCHAR(50), UNIQUE, NOT NULL
    license_number = models.CharField(
        max_length=50, 
        unique=True, 
        null=False, 
        blank=False,
        help_text="The trade/operating license number for verification."
    )

    # acso_id: Registration ID from the Authority for Civil Society Org.
    # Constraints: VARCHAR(50), UNIQUE, NOT NULL
    acso_id = models.CharField(
        max_length=50, 
        unique=True, 
        null=False, 
        blank=False,
        help_text="Registration ID from the Authority for Civil Society Org (ACSO)."
    )

    # bank_account_chapa: Verified IBAN/Account for Chapa 95/5 split execution.
    # Constraints: VARCHAR(34), NOT NULL
    bank_account_chapa = models.CharField(
        max_length=34, 
        null=False, 
        blank=False,
        help_text="Verified IBAN/Account for Chapa 95/5 split execution."
    )

    # is_locked: Programmatic flag that disables "Approve" and "Create" capabilities.
    # Constraints: BOOLEAN, Default: FALSE
    is_locked = models.BooleanField(
        default=False,
        help_text="Reactive flag: TRUE if a campaign exceeds 30 days without PoD."
    )

    # office_address: Verified physical location for ACSO compliance.
    # Constraints: TEXT, NOT NULL
    office_address = models.TextField(
        null=False, 
        blank=False,
        help_text="Verified physical location for ACSO compliance."
    )

    # activated_at: Date when the Super-Admin approved the NGO account.
    # Constraints: TIMESTAMP, Nullable
    activated_at = models.DateTimeField(
        null=True, 
        blank=True,
        help_text="Timestamp when the Super-Admin approved the NGO account."
    )

    class Meta:
        verbose_name = "NGO"
        verbose_name_plural = "NGOs"
        # Database table name as per logical design
        db_table = 'ngos'

    def __str__(self):
        return self.ngo_name