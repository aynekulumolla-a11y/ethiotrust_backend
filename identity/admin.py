from django.contrib import admin
from django.utils.html import format_html
from .models import NGO, NGOStaff,Permission, UserPermission,NGOBlacklist, GlobalFaydaBlacklist
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.html import format_html
from .models import User

class NGOStaffInline(admin.TabularInline):
    
    model = NGOStaff
    extra = 1 
    fields = ('user', 'staff_role', 'can_approve')
    autocomplete_fields = ['user'] 

@admin.register(NGO)
class NGOAdmin(admin.ModelAdmin):
    """
    Professional NGO Management Interface.
    """
   
    list_display = (
        'ngo_name', 
        'license_number', 
        'admin_user_link', 
        'is_locked_status', 
        'activated_at',
        'created_at'
    )
    list_filter = ('is_locked', 'activated_at', 'supported_sectors')
    search_fields = ('ngo_name', 'license_number', 'acso_certificate')
    ordering = ('-created_at',)
    
    
    fieldsets = (
        ('Institutional Identity', {
            'fields': ('ngo_name', 'license_number', 'acso_certificate', 'supported_sectors'),
            'description': "Official registration details for ACSO compliance."
        }),
        ('Financial & Compliance', {
            'fields': ('bank_account_chapa', 'chapa_subaccount_id', 'is_locked'),
            'classes': ('collapse',), 
        }),
        ('Location & Administration', {
            'fields': ('office_address', 'admin_user', 'onboarded_by', 'activated_at'),
        }),
    )

    inlines = [NGOStaffInline]
    filter_horizontal = ('supported_sectors',) 
    autocomplete_fields = ['admin_user', 'onboarded_by'] 
    readonly_fields = ('created_at', 'updated_at')

   

    @admin.display(description="Admin User")
    def admin_user_link(self, obj):
       
        if obj.admin_user:
            return format_html('<a href="/admin/identity/user/{}/change/">{}</a>', 
                               obj.admin_user.user_id, obj.admin_user.full_name)
        return "-"

    @admin.display(description="Lock Status")
    def is_locked_status(self, obj):
       
        if obj.is_locked:
            return format_html('<span style="color: red; font-weight: bold;">Locked 🔒</span>')
        return format_html('<span style="color: green; font-weight: bold;">Active ✅</span>')

    def save_model(self, request, obj, form, change):
        
        if not change: 
            obj.onboarded_by = request.user
        super().save_model(request, obj, form, change)

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """
    EthioTrust Unified Identity Management.
    """
    
    list_display = (
        'email', 
        'full_name', 
        'phone_number', 
        'get_trust_badge', 
        'fayda_status_icon', 
        'is_staff', 
        'is_active'
    )
    
    list_filter = (
        'trust_level', 
        'fayda_status', 
        'is_staff', 
        'is_superuser', 
        'is_banned',
        'auth_provider'
    )
    
    search_fields = ('email', 'full_name', 'phone_number', 'fayda_id')
    ordering = ('-created_at',)

    
    fieldsets = (
        ('Basic Identity', {
            'fields': ('email', 'password', 'full_name', 'phone_number', 'auth_provider', 'social_id')
        }),
        ('Verification & Trust Level', {
            'fields': ('trust_level', 'fayda_status', 'fayda_id', 'is_profile_complete'),
            'description': "National ID (Fayda) integration and Level 1/2 statuses."
        }),
        ('Institutional Context', {
            'fields': ('ngo',),
            'description': "Links the user to a specific NGO (for staff/admins)."
        }),
        ('Security & Access Control', {
            'fields': ('is_active', 'is_staff', 'is_superuser', 'is_banned', 'ban_reason'),
        }),
        ('MFA Settings', {
            'fields': ('mfa_enabled', 'mfa_type', 'mfa_secret'),
            'classes': ('collapse',), 
        }),
        ('Audit Metadata', {
            'fields': ('last_login_ip', 'last_login', 'created_at', 'updated_at'),
        }),
    )

    
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'password', 'full_name', 'phone_number', 'is_staff', 'is_active'),
        }),
    )

    readonly_fields = ('created_at', 'updated_at', 'last_login', 'last_login_ip')

    # --- Custom Methods for Display ---

    @admin.display(description="Trust Level")
    def get_trust_badge(self, obj):
      
        colors = {1: "#6c757d", 2: "#28a745"} # Level 1 Gray, Level 2 Green
        level_name = "Level 2 (Verified)" if obj.trust_level == 2 else "Level 1 (Basic)"
        return format_html(
            '<span style="background-color: {}; color: white; padding: 2px 8px; border-radius: 10px; font-size: 0.85em;">{}</span>',
            colors.get(obj.trust_level, "#000"),
            level_name
        )

    @admin.display(description="Fayda Verified", boolean=True)
    def fayda_status_icon(self, obj):
    
        return obj.fayda_status

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        is_superuser = request.user.is_superuser
        if not is_superuser:

            pass
        return form

    def save_model(self, request, obj, form, change):
        """User save ሲደረግ ተጨማሪ ሎጂክ ካስፈለገ እዚህ ይገባል"""
        super().save_model(request, obj, form, change)


@admin.register(NGOStaff)
class NGOStaffAdmin(admin.ModelAdmin):
    """
    NGO Staff Management Interface.
    Tracks institutional roles and approval authorities.
    """
    
    # --- ዝርዝር ገጽ (List View) ---
    list_display = (
        'user_full_name', 
        'ngo_name', 
        'staff_role', 
        'can_approve_status', 
        'created_at'
    )
    
    list_filter = (
        'staff_role', 
        'can_approve', 
        'ngo', 
        'created_at'
    )
    
    
    search_fields = (
        'user__full_name', 
        'user__email', 
        'ngo__ngo_name'
    )
    
   
    fieldsets = (
        ('Staff Assignment', {
            'fields': ('user', 'ngo'),
            'description': "Link a user identity to an institutional tenant."
        }),
        ('Role & Permissions', {
            'fields': ('staff_role', 'can_approve'),
            'description': "Define the operational scope and authorities."
        }),
        ('Audit Trail', {
            'fields': ('onboarded_by', 'created_at', 'updated_at'),
        }),
    )

    
    autocomplete_fields = ['user', 'ngo', 'onboarded_by']
    
    readonly_fields = ('created_at', 'updated_at')

    # --- Custom Display Methods ---

    @admin.display(description="Staff Name", ordering='user__full_name')
    def user_full_name(self, obj):
        return obj.user.full_name

    @admin.display(description="NGO", ordering='ngo__ngo_name')
    def ngo_name(self, obj):
        return obj.ngo.ngo_name

    @admin.display(description="Can Approve", boolean=True)
    def can_approve_status(self, obj):
        return obj.can_approve

    def save_model(self, request, obj, form, change):
       
        if not change: 
            obj.onboarded_by = request.user
        super().save_model(request, obj, form, change)



@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    """
    Registry for all granular system permissions.
    """
    list_display = ('permission_name', 'module_tag', 'description')
    list_filter = ('module_tag',)
    search_fields = ('permission_name', 'module_tag')
    ordering = ('module_tag', 'permission_name')

    # Grouping by module makes it easier for admins to find specific permissions
    fieldsets = (
        ('Permission Identity', {
            'fields': ('permission_name', 'description')
        }),
        ('Classification', {
            'fields': ('module_tag',)
        }),
    )


@admin.register(UserPermission)
class UserPermissionAdmin(admin.ModelAdmin):
    """
    The bridge table linking users to specific granular permissions.
    """
    list_display = ('user', 'permission', 'granted_by', 'created_at')
    list_filter = ('permission__module_tag', 'created_at')
    
    # Enable fast lookup for large user/permission datasets
    search_fields = (
        'user__full_name', 
        'user__email', 
        'permission__permission_name'
    )
    
    # Use autocomplete to avoid heavy dropdowns
    autocomplete_fields = ['user', 'permission', 'granted_by']
    
    readonly_fields = ('created_at', 'updated_at')

    def save_model(self, request, obj, form, change):
        """
        Automatically log which admin is granting this permission.
        """
        if not change: # If creating a new assignment
            obj.granted_by = request.user
        super().save_model(request, obj, form, change)
@admin.register(NGOBlacklist)
class NGOBlacklistAdmin(admin.ModelAdmin):
    """
    Management for NGO-specific user restrictions.
    """
    list_display = ('user', 'ngo', 'reviewer', 'created_at')
    list_filter = ('ngo', 'created_at')
    search_fields = (
        'user__full_name', 
        'user__email', 
        'ngo__ngo_name', 
        'reason'
    )
    
    # Using autocomplete for fast lookup in large datasets
    autocomplete_fields = ['ngo', 'user', 'reviewer']
    
    readonly_fields = ('created_at',)

    fieldsets = (
        ('Restriction Target', {
            'fields': ('ngo', 'user')
        }),
        ('Justification', {
            'fields': ('reason', 'reviewer')
        }),
        ('Audit', {
            'fields': ('created_at',),
        }),
    )

    def save_model(self, request, obj, form, change):
        """
        Auto-assign the current admin as the reviewer if not provided.
        """
        if not obj.reviewer:
            obj.reviewer = request.user
        super().save_model(request, obj, form, change)


@admin.register(GlobalFaydaBlacklist)
class GlobalBlacklistAdmin(admin.ModelAdmin):
    """
    System-wide fraud prevention using hashed National IDs.
    """
    list_display = ('fayda_id_hash_short', 'original_user', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('fayda_id_hash', 'reason', 'original_user__full_name')
    
    autocomplete_fields = ['original_user']
    readonly_fields = ('created_at',)

    fieldsets = (
        ('Security Identity', {
            'fields': ('fayda_id_hash', 'original_user'),
            'description': "Hashed Fayda ID to prevent re-registration of fraudulent users."
        }),
        ('Case Details', {
            'fields': ('reason', 'created_at')
        }),
    )

    @admin.display(description="Fayda Hash (Short)")
    def fayda_id_hash_short(self, obj):
        """Show only the beginning of the hash for cleaner UI."""
        return f"{obj.fayda_id_hash[:15]}..."