from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.conf import settings
from core.models import TimeStampedModel, ActivatableModel, UUIDModel
from .managers import MyManager
from core import constants as C



class NGO(TimeStampedModel, ActivatableModel, UUIDModel):
    """
    NGO Table - Section 3.4.2.2 (The Institutional Entity)
    Represents legal entities for Multi-Tenant Data Isolation and 
    implements the 30-Day PoD Compliance Hard-Lock logic.
    """
    
    # --- Primary Key ---
    ngo_id = models.BigAutoField(primary_key=True)

    # --- Institutional Identification ---
    ngo_name = models.CharField(
        max_length=C.FIELD_LIMITS['NAME'],
        unique=True, 
        help_text="Official registered name of the NGO."
    )
    license_number = models.CharField(
        max_length=C.FIELD_LIMITS['ID_NUMBER'],
        unique=True, 
        help_text="Verified trade/operating license number."
    )
    acso_certificate = models.CharField(
        max_length=C.FIELD_LIMITS['ID_NUMBER'],
        unique=True, 
        help_text="Registration ID from the Authority for Civil Society Organizations."
        )
    supported_sectors = models.ManyToManyField(
        'campaigns.CampaignCategory', 
        related_name='eligible_ngos',
        blank=True,
        help_text="The specific sectors this NGO is authorized to support (e.g., Medical, Social)."
    )
    # --- Financial & Compliance (Section 1.4) ---
    bank_account_chapa = models.CharField(
        max_length=50, 
        help_text="Verified account details for Chapa 95/5 split execution."
    )
    
    # The PoD Lock logic (FR-2.4)
    is_locked = models.BooleanField(
        default=False, 
        help_text="Compliance Flag: If True, 'Approve' and 'Create' buttons are disabled."
    )

    # --- Location & Traceability ---
    office_address = models.TextField(help_text="Verified physical location for ACSO compliance.")
    
    # --- Administration & Onboarding (Section 3.4.2.2) ---
    # Representative head (Foreign Key to User)
    admin_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="headed_ngo",
        help_text="Links the NGO to its legal representative (Head Admin)."
    )
    # በ Chapa Dashboard ላይ NGOው ሲመዘገብ የሚሰጥ ID
    chapa_subaccount_id = models.CharField(
        max_length=100, 
        null=True, 
        blank=True,
        help_text="The Subaccount ID from Chapa for automated 95/5 split."
    )
    # Super-Admin who approved the registration
    onboarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="onboarded_ngos",
        help_text="Links to the Super-Admin who approved the NGO."
    )

    activated_at = models.DateTimeField(
        null=True, 
        blank=True,
        help_text="Date when the Super-Admin finalized the onboarding."
    )

    class Meta:
        db_table = 'NGO'
        verbose_name = "NGO Institution"
        verbose_name_plural = "NGO Institutions"

    def __str__(self):
        return self.ngo_name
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
        max_length=C.FIELD_LIMITS['NAME'],
        help_text="Legal name must match Fayda ID records for Level 2."
    )
    phone_number = models.CharField(
        max_length=C.FIELD_LIMITS['PHONE'], 
        unique=True, 
        null=True, # ዳያስፖራው ባዶ እንዲተወው ይፈቅዳል
        blank=True,
        help_text="Optional for Diaspora, but must be unique if provided."
    )
    email = models.EmailField(
        max_length=C.FIELD_LIMITS['EMAIL'], 
        unique=True, 
        null=False, # አሁን ግዴታ ነው (Required)
        blank=False,
        help_text="Primary login identity and required for all users."
    )
    

    # --- Authentication Metadata ---
    AUTH_PROVIDERS = [
        (C.AUTH_PROVIDERS['LOCAL'], 'Local'),
        (C.AUTH_PROVIDERS['GOOGLE'], 'Google'),
        (C.AUTH_PROVIDERS['FACEBOOK'], 'Facebook'),
    ]
    auth_provider = models.CharField(
        max_length=20, 
        choices=AUTH_PROVIDERS, 
        default='local'
    )
    social_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    # --- Trust Levels & Verification (Section 1.4 & 5.1.2) ---
    TRUST_LEVEL_CHOICES = [
        (C.TRUST_LEVELS['BASIC'], 'Level 1: Basic'),
        (C.TRUST_LEVELS['VERIFIED'], 'Level 2: Verified'),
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
    fayda_id = models.CharField(
        max_length=20, 
        unique=True, 
        null=True, 
        blank=True,
        help_text="National ID (FIN) - Must be unique across all users."
    )

    # --- System Access & Security ---
    # --- System Access & Security (Updated) ---
    is_active = models.BooleanField(
        default=False, 
        help_text="True if email/phone is verified. False for pending registrations."
    )
    is_banned = models.BooleanField(
        default=False, 
        help_text="Permanent restriction due to fraud or policy violation."
    )
    is_profile_complete = models.BooleanField(
        default=True, 
        help_text="ተጠቃሚው ሁሉንም ግዴታ የሆኑ መረጃዎችን (እንደ ኢሜል) ማሟላቱን ያሳያል።"
    )
    ban_reason = models.TextField(
        null=True, 
        blank=True, 
        help_text="Internal note explaining why the user was banned."
    )
    last_login_ip = models.GenericIPAddressField(
        null=True, 
        blank=True, 
        help_text="Stored for fraud detection and auditing."
    )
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
    mfa_secret = models.CharField(
        max_length=32, 
        null=True, 
        blank=True, 
        help_text="TOTP secret key for Google Authenticator (TOTP)."
    )
    mfa_type = models.CharField(
        max_length=20,
        choices=[
            ('EMAIL', 'Email OTP'), 
            ('TOTP', 'Google Authenticator')
        ],
        default='EMAIL',
        help_text="The preferred second-factor authentication method."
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
    USERNAME_FIELD = 'email' # 'phone_number' የነበረውን ወደ 'email' ቀይረው
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        db_table = 'USER' # Enforcing table name from Section 3.4.2.1
        verbose_name = 'User'
        verbose_name_plural = 'Users'

    def __str__(self):
        return f"{self.full_name} ({self.phone_number or self.email})"
class NGOStaff(TimeStampedModel, ActivatableModel, UUIDModel):
    """
    NGO_STAFF Table - Section 3.4.2.3 (The Institutional Link)
    Links a USER identity to an NGO entity with granular permissions.
    Implements Multi-Tenant Isolation and Institutional Accountability.
    """

    # --- Primary Key ---
    staff_id = models.BigAutoField(primary_key=True)

    # --- Relationships ---
    ngo = models.ForeignKey(
        'NGO', 
        on_delete=models.CASCADE, 
        related_name='staff_members',
        help_text="Links the staff member to their specific NGO tenant."
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='staff_profiles',
        help_text="Links to the user's unified identity profile."
    )

    # --- Roles & Permissions ---
    ROLE_CHOICES = [
        (C.ROLES['REVIEWER'], 'Reviewer'),
        (C.ROLES['ACCOUNTANT'], 'Accountant'),
    ]
    staff_role = models.CharField(
        max_length=20, 
        choices=ROLE_CHOICES, 
        default='Reviewer',
        help_text="Defines primary responsibilities within the NGO."
    )

    can_approve = models.BooleanField(
        default=True, 
        help_text="Grant/Revoke authority to set campaigns to 'Live' status."
    )

    # --- Governance & Audit ---
    onboarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='staff_onboarded',
        help_text="The NGO Head Admin who created this staff account."
    )

    # Note: 'is_active' is inherited from ActivatableModel to manage status.
    # Note: 'created_at' (joined_at) is inherited from TimeStampedModel.

    class Meta:
        db_table = 'NGO_STAFF'
        verbose_name = "NGO Staff Member"
        verbose_name_plural = "NGO Staff Members"
        #
        unique_together = ('ngo', 'user')

    def __str__(self):
        return f"{self.user.full_name} - {self.ngo.ngo_name} ({self.staff_role})"
class Permission(TimeStampedModel, ActivatableModel, UUIDModel):
    """
    PERMISSION Table - Section 3.4.2.4 (Granular Access Control)
    Defines specific action-based permissions for the platform.
    Used for Permission-Based Access Control (PBAC).
    """

    # --- Primary Key ---
    permission_id = models.BigAutoField(primary_key=True)

    # --- Permission Identity ---
    permission_name = models.CharField(
        max_length=100, 
        unique=True, 
        help_text="Unique code name (e.g., CAN_APPROVE_CAMPAIGN, CAN_UPLOAD_POD)."
    )
    
    description = models.TextField(
        help_text="Human-readable explanation of what the permission allows."
    )

    # --- Classification ---
    module_tag = models.CharField(
        max_length=50, 
        help_text="Categorizes the permission (e.g., 'CMM' for Campaign, 'PFM' for Payment)."
    )

    class Meta:
        db_table = 'PERMISSION'
        verbose_name = "Permission"
        verbose_name_plural = "Permissions"

    def __str__(self):
        return f"{self.permission_name} [{self.module_tag}]"
class UserPermission(TimeStampedModel, ActivatableModel, UUIDModel):
    """
    USER_PERMISSIONS Table - Section 3.4.2.5 (The Permission Bridge)
    Links users to specific granular permissions.
    Supports decentralized administration and hierarchical auditing.
    """

    # --- Composite-like Primary Key / Foreign Keys ---
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='user_specific_permissions',
        help_text="Reference to the user receiving the permission."
    )
    permission = models.ForeignKey(
        'Permission', 
        on_delete=models.CASCADE, 
        related_name='granted_to_users',
        help_text="Reference to the specific permission being granted."
    )

    # --- Audit & Governance ---
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='permissions_assigned_by_me',
        help_text="The Admin (Super-Admin or NGO Head) who authorized the access."
    )

    # Note: 'granted_at' is inherited from 'created_at' in TimeStampedModel.

    class Meta:
        db_table = 'USER_PERMISSIONS'
        verbose_name = "User Permission Assignment"
        verbose_name_plural = "User Permission Assignments"
        # አንድ ተጠቃሚ አንድን ፈቃድ ደጋግሞ ማግኘት የለበትም
        unique_together = ('user', 'permission')

    def __str__(self):
        return f"{self.user.full_name} -> {self.permission.permission_name}"
class NGOBlacklist(TimeStampedModel, UUIDModel):
    """
    NGO_BLACKLIST - አንድ NGO አንድን ተጠቃሚ በራሱ ደረጃ የሚከለክልበት።
    """
    ngo = models.ForeignKey('NGO', on_delete=models.CASCADE, related_name='blacklisted_users')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='blocked_by_ngos')
    reason = models.TextField(help_text="Blacklist የተደረገበት ምክንያት")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        related_name='manual_blocks'
    )

    class Meta:
        db_table = 'NGO_BLACKLIST'
        unique_together = ('ngo', 'user')

class GlobalFaydaBlacklist(TimeStampedModel):
    """
    GLOBAL_FAYDA_BLACKLIST - በሲስተም ደረጃ የታገዱ መታወቂያዎች።
    """
    fayda_id_hash = models.CharField(max_length=255, unique=True)
    reason = models.TextField()
    original_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    class Meta:
        db_table = 'GLOBAL_FAYDA_BLACKLIST'