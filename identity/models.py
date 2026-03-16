"""
Identity Models for the EthioTrust Platform.

This module defines the core user entities, including the Custom User model,
NGO profiles, and their associated relationships. It integrates with 
National ID (Fayda) verification states and role-based access control.

Inherits from: core.models (TimeStampedModel, ActivatableModel, UUIDModel)
"""

from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _

# Core system imports
from core.models import TimeStampedModel, ActivatableModel, UUIDModel
from core import constants as C

# Local module imports
from .managers import EthioTrustUserManager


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
        db_index=True, # Added for performance
        help_text="Official registered name of the NGO."
    )
    license_number = models.CharField(
        max_length=C.FIELD_LIMITS['ID_NUMBER'],
        unique=True, 
        db_index=True, # Added for performance
        help_text="Verified trade/operating license number."
    )
    acso_certificate = models.CharField(
        max_length=C.FIELD_LIMITS['ID_NUMBER'],
        unique=True, 
        db_index=True, # Added for performance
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
        db_index=True, # Added for quick compliance filtering
        help_text="Compliance Flag: If True, 'Approve' and 'Create' buttons are disabled."
    )

    # --- Location & Traceability ---
    office_address = models.TextField(
        max_length=C.FIELD_LIMITS['ADDRESS'], # Linked to constants
        help_text="Verified physical location for ACSO compliance."
    )
    
    # --- Administration & Onboarding (Section 3.4.2.2) ---
    admin_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="headed_ngo", # ያንተ ኦሪጅናል ስም
        help_text="Links the NGO to its legal representative (Head Admin)."
    )
    chapa_subaccount_id = models.CharField(
        max_length=100, 
        null=True, 
        blank=True,
        help_text="The Subaccount ID from Chapa for automated 95/5 split."
    )
    onboarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="onboarded_ngos", # ያንተ ኦሪጅናል ስም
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
        ordering = ['-created_at']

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
        db_index=True, # Added for faster profile searching
        help_text="Legal name must match Fayda ID records for Level 2."
    )
    phone_number = models.CharField(
        max_length=C.FIELD_LIMITS['PHONE'], 
        unique=True, 
        null=True, 
        blank=True,
        db_index=True, # Faster lookups for phone-based login/verification
        help_text="Optional for Diaspora, but must be unique if provided."
    )
    email = models.EmailField(
        max_length=C.FIELD_LIMITS['EMAIL'], 
        unique=True, 
        null=False, 
        blank=False,
        db_index=True, # Crucial for high-speed authentication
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
        default=C.AUTH_PROVIDERS['LOCAL'] # Uses core constants
    )
    social_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    # --- Trust Levels & Verification (Section 1.4 & 5.1.2) ---
    TRUST_LEVEL_CHOICES = [
        (C.TRUST_LEVELS['BASIC'], 'Level 1: Basic'),
        (C.TRUST_LEVELS['VERIFIED'], 'Level 2: Verified'),
    ]
    trust_level = models.SmallIntegerField(
        choices=TRUST_LEVEL_CHOICES, 
        default=C.TRUST_LEVELS['BASIC'], # Linked to constants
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
        db_index=True, # Index for Fayda-based lookups
        help_text="National ID (FIN) - Must be unique across all users."
    )

    # --- System Access & Security ---
    is_active = models.BooleanField(
        default=False, 
        db_index=True, # Added for quick filtering of active users
        help_text="True if email/phone is verified. False for pending registrations."
    )
    is_banned = models.BooleanField(
        default=False, 
        db_index=True, # Added for fraud check performance
        help_text="Permanent restriction due to fraud or policy violation."
    )
    is_profile_complete = models.BooleanField(
        default=True, 
        help_text="ተጠቃሚው ሁሉንም ግዴታ የሆኑ መረጃዎችን ማሟላቱን ያሳያል።"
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

    # --- Institutional Linkage ---
    ngo = models.ForeignKey(
        'NGO', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='associated_users', 
        help_text="The organization the user belongs to (if NGO staff)."
    )

    # --- Manager ---
    objects = EthioTrustUserManager()

    # --- Configuration ---
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        db_table = 'USER'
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
        related_name='staff_members', # ያንተ ኦሪጅናል ስም
        help_text="Links the staff member to their specific NGO tenant."
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='staff_profiles', # ያንተ ኦሪጅናል ስም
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
        default=C.ROLES['REVIEWER'], # Linked to core constants
        db_index=True, # Added for faster role-based filtering
        help_text="Defines primary responsibilities within the NGO."
    )

    can_approve = models.BooleanField(
        default=True, 
        db_index=True, # Index added for permission auditing
        help_text="Grant/Revoke authority to set campaigns to 'Live' status."
    )

    # --- Governance & Audit ---
    onboarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='staff_onboarded', # ያንተ ኦሪጅናል ስም
        help_text="The NGO Head Admin who created this staff account."
    )

    class Meta:
        db_table = 'NGO_STAFF'
        verbose_name = "NGO Staff Member"
        verbose_name_plural = "NGO Staff Members"
        # Modern Django constraint for better indexing and safety
        constraints = [
            models.UniqueConstraint(fields=['ngo', 'user'], name='unique_ngo_staff_link')
        ]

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
        max_length=C.FIELD_LIMITS['NAME'], # Linked to constants
        unique=True, 
        db_index=True, # Added for high-speed access checks
        help_text="Unique code name (e.g., CAN_APPROVE_CAMPAIGN, CAN_UPLOAD_POD)."
    )
    
    description = models.TextField(
        help_text="Human-readable explanation of what the permission allows."
    )

    # --- Classification ---
    module_tag = models.CharField(
        max_length=50, 
        db_index=True, # Added for module-specific permission filtering
        help_text="Categorizes the permission (e.g., 'identity', 'campaigns', 'payments')."
    )

    class Meta:
        db_table = 'PERMISSION'
        verbose_name = "Permission"
        verbose_name_plural = "Permissions"
        ordering = ['module_tag', 'permission_name']

    def __str__(self):
        return f"{self.permission_name} [{self.module_tag}]"
class UserPermission(TimeStampedModel, ActivatableModel, UUIDModel):
    """
    USER_PERMISSIONS Table - Section 3.4.2.5 (The Permission Bridge)
    Links users to specific granular permissions.
    Supports decentralized administration and hierarchical auditing.
    """

    # --- Relationships ---
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='user_specific_permissions', # ያንተ ኦሪጅናል ስም
        help_text="Reference to the user receiving the permission."
    )
    permission = models.ForeignKey(
        'Permission', 
        on_delete=models.CASCADE, 
        related_name='granted_to_users', # ያንተ ኦሪጅናል ስም
        help_text="Reference to the specific permission being granted."
    )

    # --- Audit & Governance ---
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='permissions_assigned_by_me', # ያንተ ኦሪጅናል ስም
        help_text="The Admin (Super-Admin or NGO Head) who authorized the access."
    )

    class Meta:
        db_table = 'USER_PERMISSIONS'
        verbose_name = "User Permission Assignment"
        verbose_name_plural = "User Permission Assignments"
        # Modern constraint for database-level data integrity
        constraints = [
            models.UniqueConstraint(fields=['user', 'permission'], name='unique_user_permission')
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.full_name} -> {self.permission.permission_name}"
class NGOBlacklist(TimeStampedModel, UUIDModel):
    """
    NGO_BLACKLIST Table - Per-NGO level user restriction.
    Allows NGOs to ban specific donors or staff within their own tenant scope.
    """
    ngo = models.ForeignKey(
        'NGO', 
        on_delete=models.CASCADE, 
        related_name='blacklisted_users',
        help_text="The NGO issuing the block."
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='blocked_by_ngos',
        help_text="The user being restricted by this specific NGO."
    )
    reason = models.TextField(help_text="Official reason for the blacklist entry.")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        db_index=True, # Added for auditing performance
        related_name='manual_blocks',
        help_text="The staff member or admin who authorized the block."
    )

    class Meta:
        db_table = 'NGO_BLACKLIST'
        constraints = [
            models.UniqueConstraint(fields=['ngo', 'user'], name='unique_ngo_user_blacklist')
        ]
        verbose_name = "NGO Blacklist Entry"
        verbose_name_plural = "NGO Blacklist Entries"

    def __str__(self):
        return f"Block: {self.user.full_name} by {self.ngo.ngo_name}"


class GlobalFaydaBlacklist(TimeStampedModel, UUIDModel):
    """
    GLOBAL_FAYDA_BLACKLIST - System-wide National ID restriction.
    Prevents fraudulent identities from re-registering even if accounts are deleted.
    """
    fayda_id_hash = models.CharField(
        max_length=255, 
        unique=True, 
        db_index=True, # Crucial for blocking lookups during registration
        help_text="Secure hash of the Fayda National ID."
    )
    reason = models.TextField(help_text="Reason for the system-wide ban.")
    original_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True,
        related_name='global_bans',
        help_text="Reference to the original user account linked to this ID."
    )

    class Meta:
        db_table = 'GLOBAL_FAYDA_BLACKLIST'
        verbose_name = "Global Fayda Blacklist"
        verbose_name_plural = "Global Fayda Blacklists"

    def __str__(self):
        return f"Global Ban: {self.fayda_id_hash[:10]}..."