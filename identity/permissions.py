"""
Identity and Access Control Permissions for EthioTrust.

This module defines custom DRF permission classes to enforce multi-tenant isolation, 
Trust Level requirements (KYC), and institutional staff policies.
Reference: SRS Chapter 5 (Security Requirements).
"""

from rest_framework import permissions
from core import constants as C
from core.exceptions import (
    IdentityError, 
    PermissionDeniedError, 
    ComplianceError, 
    ServiceUnavailableError
)

# Internal Module Imports
from .services import IdentityVerificationService
from .models import NGOStaff, NGOBlacklist, GlobalFaydaBlacklist
from .utils import get_cached_verification_status, check_fayda_circuit_breaker

# Professional categorization of permissions starts here...

# ==========================================
# 1. KYC & IDENTITY GUARDS
# ==========================================
class IsLevel2Verified(permissions.BasePermission):
    """
    SRS Section 3.4.2: Enforces Trust Level 2 (Fayda) requirements.
    Mandatory for high-risk actions like campaign creation, while 
    allowing lower-tier users to perform basic actions like donations.
    """
    
    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        # 1. Restrict sensitive actions (e.g., Campaign Creation)
        if getattr(view, 'action', None) == 'create':
            if user.trust_level < C.TRUST_LEVELS['VERIFIED']:
                raise IdentityError(
                    detail="Level 2 (Fayda) verification is required to create a campaign.",
                    code="campaign_creation_restricted"
                )
            return True

        # 2. Allow general actions (Donations, Viewing)
        # Note: Financial limits for Level 1 donors are handled in DonationService.
        return True


class IsIdentityClean(permissions.BasePermission):
    """
    SRS 3.4.1 & ReputationService Integration:
    Acts as the 'Gatekeeper' to block users based on Global or Local blacklist status.
    """

    def has_permission(self, request, view):
        user = request.user
        
        # 1. Skip check for unauthenticated users
        if not user or not user.is_authenticated:
            return True

        # 2. Global Ban Check (Cross-entity protection)
        # Uses Fayda hashing to identify globally banned entities even if they rotate accounts.
        fayda_val = getattr(user, 'fayda_id_hash', None)
        if user.fayda_status and fayda_val:
            if GlobalFaydaBlacklist.objects.filter(fayda_id_hash=fayda_val).exists():
                raise IdentityError(
                    detail="This National ID (Fayda) has been permanently banned from the system.",
                    code="global_fayda_ban"
                )

        # 3. Local NGO Blacklist Check 
        # Prevents a user from interacting with a specific NGO that has previously blocked them.
        if hasattr(view, 'get_ngo'):
            target_ngo = view.get_ngo()
            if NGOBlacklist.objects.filter(ngo=target_ngo, user=user).exists():
                raise IdentityError(
                    detail="Access Denied: You have been restricted by this specific organization.",
                    code="local_ngo_ban"
                )

        # 4. Account Integrity Check
        # Blocks accounts deactivated by ReputationService (e.g., threshold >= 3 reports).
        if not user.is_active:
             raise IdentityError(
                 detail="Your account has been deactivated for security or compliance reasons.", 
                 code="account_deactivated"
             )

        return True
    
class IsNGOAdminOnly(permissions.BasePermission):
    """
    SRS Section 3.4.2.2 & 5.1.2-B: Institutional Authority Guard.
    Ensures the requester is the officially designated Head Admin of the NGO, 
    as defined via NGOService and GovernanceService.
    """

    message = "Administrative privileges for this specific organization are required."

    def has_permission(self, request, view):
        user = request.user

        # 1. Identity & Affiliation Check
        # Verify the user is authenticated and linked to an existing NGO entity.
        if not user or not user.is_authenticated or not user.ngo:
            return False

        # 2. Infrastructure Bypass
        # Superusers retain global management rights across all entities.
        if user.is_superuser:
            return True

        # 3. Head Admin Verification
        # Validates that the requester matches the 'admin_user' field on the NGO model.
        # This aligns with the ownership transfer logic in GovernanceService.update_ngo_admin.
        is_admin = user.ngo.admin_user == user

        if not is_admin:
            raise PermissionDeniedError(
                detail=self.message,
                code="ngo_admin_access_required"
            )

        return True


class IsTenantMember(permissions.BasePermission):
    """
    SRS Section 3.4.1 & StaffService Integration:
    Enforces strict 'Tenant Isolation' at the API level.
    Ensures staff members can only access or modify data belonging to their own NGO.
    """

    message = "Unauthorized: You do not have access to data from other organizations."

    def has_permission(self, request, view):
        """
        Broad access check: Verifies if the user is authenticated and belongs to any NGO.
        """
        user = request.user
        
        if user.is_superuser:
            return True
            
        return bool(user.is_authenticated and user.ngo)

    def has_object_permission(self, request, view, obj):
        """
        Object-level validation: Ensures the specific target record (Campaign, Staff, etc.)
        shares the same NGO affiliation as the requester.
        """
        user = request.user

        if user.is_superuser:
            return True

        # 1. Resolve Object NGO Affiliation
        # Dynamically determine the NGO linked to the target object.
        target_ngo = None
        
        if hasattr(obj, 'ngo'):
            target_ngo = obj.ngo
        elif hasattr(obj, 'user') and hasattr(obj.user, 'ngo'): 
            # Case for NGOStaff objects or similar profile-linked records.
            target_ngo = obj.user.ngo

        # 2. Isolation Verification
        if target_ngo == user.ngo:
            return True
            
        # 3. Compliance Enforcement
        # Matches the error code used in PermissionService for cross-tenant breach attempts.
        raise PermissionDeniedError(
            detail=self.message,
            code="tenant_isolation_breach"
        )
        
class IsComplianceActive(permissions.BasePermission):
    """
    SRS 3.6.3 & ComplianceService: 'Midnight Policeman' Guard.
    Prevents NGOs from approving or activating new campaigns if they are 'is_locked' 
    due to overdue PoD (Proof of Donation) reports.
    """
    message = "Institutional Lock Active: Your organization is restricted due to missing PoD reports."

    def has_permission(self, request, view):
        user = request.user
        
        # 1. Infrastructure Bypass
        # Superusers are not restricted by automated institutional locks.
        if user.is_superuser:
            return True

        current_action = getattr(view, 'action', None)

        # 2. Handling 'Create' Action
        # Permission is granted here because the specific NGO is selected during the 
        # service layer execution (CampaignLifecycleService.initiate_campaign).
        if current_action == 'create':
            return True

        # 3. Handling NGO Staff Actions (Approve/Activate/Claim)
        # Ensures that reviewers cannot process new work if their NGO is non-compliant.
        if current_action in ['approve', 'activate', 'claim']:
            if not hasattr(user, 'ngo') or not user.ngo:
                return False
                
            if user.ngo.is_locked:
                raise ComplianceError(
                    detail=self.message,
                    code="ngo_compliance_lock_active"
                )

        return True


class CanReviewCampaign(permissions.BasePermission):
    """
    SRS Section 3.4.2.3 & StaffService Integration:
    Validates that the user holds the 'Reviewer' role and possesses 
    explicit approval authority as assigned via StaffService.
    """

    message = "Unauthorized: You do not have the required reviewer privileges to approve campaigns."

    def has_permission(self, request, view):
        user = request.user
        
        # 1. Base Identity Validation
        if not user.is_authenticated or not user.is_staff or not user.ngo:
            return False

        # 2. Administrative Override
        if user.is_superuser:
            return True

        # 3. Role-Based Access Validation (RBAC)
        # Checks the 'can_approve' flag which is strictly enforced during StaffService.add_staff.
        try:
            staff_profile = NGOStaff.objects.get(
                user=user, 
                ngo=user.ngo, 
                is_active=True
            )
            
            if staff_profile.can_approve:
                return True
            
            raise PermissionDeniedError(
                detail=self.message,
                code="insufficient_reviewer_privileges"
            )

        except NGOStaff.DoesNotExist:
            # Handle cases where staff status was revoked via StaffService.update_staff_status.
            return False


class IsAccountantOnly(permissions.BasePermission):
    """
    SRS Section 2.2 & 5.1.2-B: Financial Segregation (SoD).
    Restricts access to financial disbursements and reporting to users 
    designated with the 'Accountant' role via StaffService.
    """

    message = "Financial Access Denied: This action requires a certified Accountant role."

    def has_permission(self, request, view):
        user = request.user
        
        # 1. Base Identity Validation
        if not user.is_authenticated or not user.is_staff or not user.ngo:
            return False

        # 2. Audit/System Override
        if user.is_superuser:
            return True

        # 3. Role-Based Verification
        # Validates the 'staff_role' attribute stored in the NGOStaff registry.
        try:
            staff_profile = NGOStaff.objects.get(
                user=user, 
                ngo=user.ngo, 
                is_active=True
            )
            
            if staff_profile.staff_role == C.ROLES['ACCOUNTANT']:
                return True
            
            raise PermissionDeniedError(
                detail=self.message,
                code="accountant_role_required"
            )

        except NGOStaff.DoesNotExist:
            return False

class IsMFAEnforced(permissions.BasePermission):
    """
    SRS Section 5.1.1-D & Profile/Staff Service Integration:
    Enforces the mandatory Multi-Factor Authentication (MFA) policy for 
    privileged accounts (Staff and Admins) as defined in ProfileService.
    """

    message = "Security Requirement: Multi-Factor Authentication (MFA) must be enabled to perform this action."

    def has_permission(self, request, view):
        user = request.user
        
        if not user or not user.is_authenticated:
            return False

        # 1. MFA Integrity Check
        # Validates the mfa_enabled flag, which is strictly set during 
        # ProfileService.toggle_mfa and StaffService.add_staff.
        if user.mfa_enabled:
            return True

        # 2. Policy Enforcement
        # Blocks access if a privileged account attempts an action without MFA.
        raise PermissionDeniedError(
            detail=self.message,
            code="mfa_required_for_action"
        )


class FaydaCircuitBreaker(permissions.BasePermission):
    """
    SRS Section 5.2.1 & IdentityVerificationService Integration:
    Implements a 'Fail-Fast' mechanism. If the National ID (Fayda) API 
    is down, it blocks requests at the gate to prevent system congestion.
    """

    def has_permission(self, request, view):
        # 1. Evaluate Circuit Status
        # Checks the cached health status of the external Fayda API using utils.
        # This aligns with the error handling in IdentityVerificationService.upgrade_to_level_2.
        if check_fayda_circuit_breaker():
            return True

        # 2. Resiliency Response
        # Throws a 503 Service Unavailable error if the external dependency is failing.
        raise ServiceUnavailableError(
            detail="The National ID (Fayda) verification service is currently unavailable. Please try again later.",
            code="fayda_service_unavailable"
        )