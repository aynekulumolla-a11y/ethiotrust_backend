from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django import forms
from django.contrib.auth.forms import UserChangeForm
from .models import (
    User, NGO, NGOStaff, Permission, 
    UserPermission, NGOBlacklist, GlobalFaydaBlacklist
)

# ==========================================
# 1. CUSTOM USER FORMS
# ==========================================

class MyUserCreationForm(forms.ModelForm):
    """
    Custom form for creating users within the Django Admin.
    Ensures passwords are correctly hashed and email is used as the primary identifier.
    """
    class Meta:
        model = User
        fields = ("email", "full_name", "phone_number", "password")

    def save(self, commit=True):
        user = super().save(commit=False)
        # Crucial: Hash the password before saving to the database
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
        return user

class MyUserChangeForm(UserChangeForm):
    """
    Custom form for updating user profiles in the Django Admin.
    """
    class Meta:
        model = User
        fields = ("email",)


# ==========================================
# 2. MODEL ADMIN REGISTRATIONS
# ==========================================

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """
    Identity Management interface.
    Organizes user data by verification status, security policies, and permissions.
    """
    form = MyUserChangeForm
    add_form = MyUserCreationForm

    list_display = (
        'email', 'full_name', 'phone_number', 
        'trust_level', 'is_staff', 'ngo', 'created_at'
    )
    list_filter = (
        'trust_level', 'fayda_status', 
        'is_staff', 'is_superuser', 'auth_provider'
    )
    search_fields = ('email', 'phone_number', 'full_name')
    ordering = ('-created_at',)

    # Detailed view organization
    fieldsets = (
        ('Identity', {'fields': ('email', 'password', 'full_name', 'phone_number', 'auth_provider')}),
        ('Verification Status', {'fields': ('trust_level', 'fayda_status', 'ngo')}),
        ('Security & MFA', {'fields': ('mfa_enabled', 'mfa_type', 'is_active')}),
        ('Permissions', {'fields': ('is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Timestamps', {'fields': ('created_at', 'updated_at')}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'password', 'full_name', 'phone_number', 'is_staff', 'is_active'),
        }),
    )
    readonly_fields = ('created_at', 'updated_at')


@admin.register(NGO)
class NGOAdmin(admin.ModelAdmin):
    """
    Institutional Management.
    Monitors NGO certification, licensing, and compliance lock status.
    """
    list_display = ('ngo_name', 'license_number', 'admin_user', 'is_locked', 'activated_at')
    list_filter = ('is_locked', 'activated_at', 'supported_sectors')
    search_fields = ('ngo_name', 'license_number', 'acso_certificate')


@admin.register(NGOStaff)
class NGOStaffAdmin(admin.ModelAdmin):
    """
    Workforce Registry.
    Tracks internal NGO roles and delegated approval authorities.
    """
    list_display = ('user', 'ngo', 'staff_role', 'can_approve', 'created_at')
    list_filter = ('staff_role', 'can_approve', 'ngo')
    search_fields = ('user__full_name', 'ngo__ngo_name')


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    """
    Permission Registry for PBAC.
    Defines available permissions categorized by system modules.
    """
    list_display = ('permission_name', 'module_tag', 'description')
    list_filter = ('module_tag',)


@admin.register(UserPermission)
class UserPermissionAdmin(admin.ModelAdmin):
    """
    Audit-linked Permission Assignments.
    Shows who granted a specific authority and when.
    """
    list_display = ('user', 'permission', 'granted_by', 'created_at')


@admin.register(NGOBlacklist)
class NGOBlacklistAdmin(admin.ModelAdmin):
    """
    Local Institutional Penalties.
    Logs users restricted by specific NGOs and the reasons for their restriction.
    """
    list_display = ('user', 'ngo', 'reason', 'reviewer', 'created_at')


@admin.register(GlobalFaydaBlacklist)
class GlobalBlacklistAdmin(admin.ModelAdmin):
    """
    System-wide Fraud Prevention Registry.
    Stores hashed National IDs of banned entities to prevent account rotation.
    """
    list_display = ('fayda_id_hash', 'original_user', 'reason', 'created_at')
    readonly_fields = ('created_at',)