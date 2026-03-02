from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, NGO, NGOStaff, Permission, UserPermission, NGOBlacklist, GlobalFaydaBlacklist


from django import forms
from django.contrib.auth.forms import UserCreationForm, UserChangeForm

# 1. አዲስ ተጠቃሚ ለመፍጠር የሚያገለግል ፎርም (username ን ያስቀራል)
# admin.py ላይ ያለውን ፎርም እንዲህ ቀይረው
class MyUserCreationForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("email", "full_name", "phone_number", "password")

    def save(self, commit=True):
        user = super().save(commit=False)
        # ፓስዎርዱን hash ለማድረግ የግዴታ ይሄ ያስፈልጋል
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
        return user
# 2. የተጠቃሚ መረጃ ለማስተካከል የሚያገለግል ፎርም
class MyUserChangeForm(UserChangeForm):
    class Meta:
        model = User
        fields = ("email",)

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # እዚህ ጋር None ከማለት ይልቅ አዲሶቹን ፎርሞች እንሰጠዋለን
    form = MyUserChangeForm
    add_form = MyUserCreationForm

    list_display = ('email', 'full_name', 'phone_number', 'trust_level', 'is_staff', 'ngo', 'created_at')
    # ... ሌላው በሙሉ ቅድም በጻፍነው ይቀጥላል ...
    list_filter = ('trust_level', 'fayda_status', 'is_staff', 'is_superuser', 'auth_provider')
    search_fields = ('email', 'phone_number', 'full_name')
    ordering = ('-created_at',)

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
    የ NGO ተቋማትን እና የቆለፋ (Lock) ሁኔታን መቆጣጠሪያ።
    """
    list_display = ('ngo_name', 'license_number', 'admin_user', 'is_locked', 'activated_at')
    list_filter = ('is_locked', 'activated_at', 'supported_sectors')
    search_fields = ('ngo_name', 'license_number', 'acso_certificate')
    # በ NGO ስር ያሉ ሰራተኞችን እዚሁ ለማየት (Inline)
    # inlines = [NGOStaffInline] 

@admin.register(NGOStaff)
class NGOStaffAdmin(admin.ModelAdmin):
    list_display = ('user', 'ngo', 'staff_role', 'can_approve', 'created_at')
    list_filter = ('staff_role', 'can_approve', 'ngo')
    search_fields = ('user__full_name', 'ngo__ngo_name')

@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ('permission_name', 'module_tag', 'description')
    list_filter = ('module_tag',)

@admin.register(UserPermission)
class UserPermissionAdmin(admin.ModelAdmin):
    list_display = ('user', 'permission', 'granted_by', 'created_at')

@admin.register(NGOBlacklist)
class NGOBlacklistAdmin(admin.ModelAdmin):
    list_display = ('user', 'ngo', 'reason', 'reviewer', 'created_at')

@admin.register(GlobalFaydaBlacklist)
class GlobalBlacklistAdmin(admin.ModelAdmin):
    list_display = ('fayda_id_hash', 'original_user', 'reason', 'created_at')
    readonly_fields = ('created_at',)