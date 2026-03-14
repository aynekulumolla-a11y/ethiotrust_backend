from rest_framework import permissions
from core import constants as C
from .services import IdentityVerificationService
from .models import NGOStaff,NGOBlacklist, GlobalFaydaBlacklist
from core.exceptions import IdentityError,PermissionDeniedError,ComplianceError,ServiceUnavailableError
from .utils import get_cached_verification_status,check_fayda_circuit_breaker

# ==========================================
# 1. KYC & IDENTITY GUARDS
# ==========================================
class IsLevel2Verified(permissions.BasePermission):
    """
    ካምፔይን ለመፍጠር Level 2 (Fayda) ግዴታ መሆኑን ያረጋግጣል።
    ልገሳን (Donation) አይነካም።
    """
    
    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        # 1. ለካምፔይን መፍጠር (Campaign Creation) ብቻ ቼክ ይደረጋል
        if getattr(view, 'action', None) == 'create':
            if user.trust_level < C.TRUST_LEVELS['VERIFIED']:
                raise IdentityError(
                    detail="ካምፔይን ለመክፈት የደረጃ 2 (Fayda) ማረጋገጫ ያስፈልጋል።",
                    code="campaign_creation_restricted"
                )
            return True

        # 2. ልገሳ (Donate) እና ሌሎች ስራዎች ላይ Level 2 ባይሆኑም እናሳልፋለን
        # ልገሳ ላይ ያለው የገንዘብ መጠን ገደብ በሰርቪሱ ሎጂክ (Donation Service) ይያዛል
        return True
class IsIdentityClean(permissions.BasePermission):
    """
    SRS 3.4.1 & ReputationService Integration:
    በ ReputationService የተመዘገቡትን ብላክሊስቶች (Global/Local) በር ላይ ሆኖ ይፈትሻል።
    """

    def has_permission(self, request, view):
        user = request.user
        
        # 1. ተጠቃሚው ካልገባ ቼክ አያስፈልገውም
        if not user.is_authenticated:
            return True

        # 2. Global Ban Check (በ ReputationService የመጣ እገዳ)
        fayda_val = getattr(user, 'fayda_id_hash', None)
        if user.fayda_status and fayda_val:
            if GlobalFaydaBlacklist.objects.filter(fayda_id_hash=fayda_val).exists():
                raise IdentityError(
                    detail="ይህ የፋይዳ መታወቂያ በሲስተሙ ውስጥ በቋሚነት ታግዷል።",
                    code="global_fayda_ban"
                )

        # 3. Local NGO Blacklist Check 
        # (ተጠቃሚው ለተወሰነ NGO ጥያቄ ሲያቀርብ ያ NGO አግዶት እንደሆነ ያያል)
        if hasattr(view, 'get_ngo'):
            target_ngo = view.get_ngo()
            if NGOBlacklist.objects.filter(ngo=target_ngo, user=user).exists():
                raise IdentityError(
                    detail="ይህ ድርጅት (NGO) ወደ ግቢው እንዳይገቡ አግዶዎታል።",
                    code="local_ngo_ban"
                )

        # 4. Active Status Check 
        # (ReputationService ላይ blacklist_count >= 3 ሲሆን is_active False ስለሚሆን እዚህ ይያዛል)
        if not user.is_active:
             raise IdentityError(
                 detail="አካውንትዎ በደህንነት ምክንያት የታገደ በመሆኑ ይህንን ተግባር ማከናወን አይችሉም።", 
                 code="account_deactivated"
             )

        return True
    
# ==========================================
# 2. INSTITUTIONAL & TENANT GUARDS
# ==========================================
class IsNGOAdminOnly(permissions.BasePermission):
    """
    SRS Section 3.4.2.2 & 5.1.2-B: Institutional Authority Guard.
    ጥያቄ አቅራቢው በ NGOService/GovernanceService መሠረት የድርጅቱ (NGO) 
    ህጋዊ የበላይ አስተዳዳሪ መሆኑን ያረጋግጣል።
    """

    message = "ይህንን ተግባር ለማከናወን የድርጅቱ (NGO) ዋና አስተዳዳሪ መሆን አለብዎት።"

    def has_permission(self, request, view):
        user = request.user

        # 1. Authentication & NGO Affiliation Check
        # ተጠቃሚው መግባቱን እና ከአንድ NGO ጋር መያያዙን እናረጋግጣለን
        if not user.is_authenticated or not user.ngo:
            return False

        # 2. Superuser Bypass
        # በ GovernanceService ላይ እንደታየው Superuser ሁሉንም ማስተዳደር ይችላል
        if user.is_superuser:
            return True

        # 3. Admin User Verification
        # በ NGO ሞዴል ላይ የተቀመጠው 'admin_user' እና ጥያቄ አቅራቢው አንድ መሆናቸውን ማረጋገጥ
        # ይህ ሎጂክ በ GovernanceService.update_ngo_admin ላይ ከሚደረገው ርክክብ ጋር የተጣጣመ ነው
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
    አንድ የ NGO ሰራተኛ የራሱን NGO መረጃዎች ብቻ ማየት/መቀየር እንዲችል ያደርጋል።
    ይህ ፐርሚሽን በ StaffService ላይ ያለውን 'Tenant Isolation' በ API ደረጃ ያስከብራል።
    """

    message = "የሌላ ድርጅት (NGO) መረጃ የማግኘት ስልጣን የለዎትም።"

    def has_permission(self, request, view):
        user = request.user
        
        # 1. Superuser ሁሉንም ማየት ይችላል (ከ NGOService/PermissionService ጋር የተጣጣመ)
        if user.is_superuser:
            return True
            
        # 2. ተጠቃሚው መግባቱን እና ከአንድ NGO ጋር መያያዙን ማረጋገጥ
        return bool(user.is_authenticated and user.ngo)

    def has_object_permission(self, request, view, obj):
        """
        Object-level check: ዩዘሩ ሊነካው የፈለገው ዳታ (ካምፔይን፣ ሰራተኛ፣ ወዘተ) 
        የራሱ NGO መሆኑን ያረጋግጣል።
        """
        user = request.user

        if user.is_superuser:
            return True

        # 1. የነገሩ (Object) ባለቤት NGO መሆኑን መፈተሽ
        # በ StaffService.update_staff_status ላይ እንዳየነው የ NGO ንፅፅር እዚህም ይተገበራል
        target_ngo = None
        
        if hasattr(obj, 'ngo'):
            target_ngo = obj.ngo
        elif hasattr(obj, 'user') and hasattr(obj.user, 'ngo'): 
            # ለምሳሌ NGOStaff ኦብጀክት ከሆነ በ user በኩል እናገኘዋለን
            target_ngo = obj.user.ngo

        if target_ngo == user.ngo:
            return True
            
        # 2. ካልሆነ 'tenant_isolation_breach' የሚል ስህተት መወርወር
        # ይህም በ PermissionService ላይ ከተቀመጠው የስህተት ኮድ ጋር አንድ አይነት ነው
        raise PermissionDeniedError(
            detail=self.message,
            code="tenant_isolation_breach"
        )
        
# ==========================================
# 3. COMPLIANCE & ROLE-BASED GUARDS
# ==========================================
class IsComplianceActive(permissions.BasePermission):
    """
    SRS 3.6.3 & ComplianceService: 'Midnight Policeman' Guard.
    NGOው 'is_locked' ከሆነ አዲስ ካምፔይን እንዳይጸድቅ (Approve) ይከለክላል።
    ማሳሰቢያ፡ 'Create' በ Service Layer ደረጃ NGO IDን በመጠቀም ቼክ ይደረጋል።
    """
    message = "ድርጅትዎ PoD ባለማቅረቡ ታግዷል። አዲስ ስራዎችን ማከናወን አይችሉም።"

    def has_permission(self, request, view):
        user = request.user
        
        # 1. Superuser በሲስተሙ ህግ አይገደብም
        if user.is_superuser:
            return True

        current_action = getattr(view, 'action', None)

        # 2. ለ 'Create' (ካምፔይን መፍጠር)
        # እዚህ ጋር ፐርሚሽኑን 'True' እንለዋለን ምክንያቱም ዩዘሩ ገና NGOውን አልመረጠም
        # ትክክለኛው ቼክ 'CampaignLifecycleService.initiate_campaign' ውስጥ ይከናወናል
        if current_action == 'create':
            return True

        # 3. ለ NGO ሰራተኞች (Approve/Activate)
        # ሪቪውየሩ ካምፔይን ሲያጸድቅ የራሱ ድርጅት (NGO) የታገደ መሆኑን ቼክ ያደርጋል
        if current_action in ['approve', 'activate', 'claim']:
            if not hasattr(user, 'ngo') or not user.ngo:
                return False # የ NGO አባል ካልሆነ ሪቪው ማድረግ አይችልም
                
            if user.ngo.is_locked:
                raise ComplianceError(
                    detail=self.message,
                    code="ngo_compliance_lock_active"
                )

        return True
class CanReviewCampaign(permissions.BasePermission):
    """
    SRS Section 3.4.2.3 & StaffService Integration:
    ተጠቃሚው በ StaffService በኩል የተሰጠው 'Reviewer' ሮል እና 
    የማጽደቅ (can_approve) ስልጣን መኖሩን ያረጋግጣል።
    """

    message = "ካምፔይን የመገምገም ወይም የማጽደቅ ስልጣን የለዎትም።"

    def has_permission(self, request, view):
        user = request.user
        
        # 1. Base Security: ተጠቃሚው መግባቱን እና የ NGO ሰራተኛ መሆኑን ማረጋገጥ
        if not user.is_authenticated or not user.is_staff or not user.ngo:
            return False

        # 2. Superuser Bypass (በሁሉም ሰርቪሶችህ ላይ Superuser ልዩ ስልጣን አለው)
        if user.is_superuser:
            return True

        # 3. Role-Based Access (በ NGOStaff ሞዴል ላይ የተመሰረተ)
        # በ StaffService.add_staff ላይ የተቀመጠውን 'final_approval_power' ሎጂክ እዚህ እናረጋግጣለን
        try:
            staff_profile = NGOStaff.objects.get(
                user=user, 
                ngo=user.ngo, 
                is_active=True
            )
            
            # ሰርቪሱ ቀድሞውኑ can_approve=True ሊሆን የሚችለው ለReviewer ብቻ መሆኑን አረጋግጧል
            # እኛ እዚህ ጋር ያንን ስልጣን መኖሩን ብቻ ነው የምናየው
            if staff_profile.can_approve:
                return True
            
            raise PermissionDeniedError(
                detail=self.message,
                code="insufficient_reviewer_privileges"
            )

        except NGOStaff.DoesNotExist:
            # ሰራተኛው በ NGOStaff ታሪክ ውስጥ ከሌለ ወይም Active ካልሆነ (StaffService.update_staff_status)
            return False
class IsAccountantOnly(permissions.BasePermission):
    """
    SRS Section 2.2 & 5.1.2-B: Financial Segregation (SOD).
    በ StaffService የተሰጠውን 'Accountant' ሮል በማረጋገጥ የገንዘብ ክፍያ 
    እና ሪፖርት ስራዎችን ይቆጣጠራል።
    """

    message = "ይህንን የፋይናንስ ተግባር ለማከናወን የሂሳብ ባለሙያ (Accountant) መሆን አለብዎት።"

    def has_permission(self, request, view):
        user = request.user
        
        # 1. Base Security: ተጠቃሚው መግባቱን እና የ NGO ሰራተኛ መሆኑን ማረጋገጥ
        # ይህ በ StaffService.add_staff ጊዜ የሚሰጥ 'is_staff' ፍቃድን መሰረት ያደርጋል
        if not user.is_authenticated or not user.is_staff or not user.ngo:
            return False

        # 2. Superuser Bypass (ለሲስተም ኦዲት እና ቁጥጥር)
        if user.is_superuser:
            return True

        # 3. Role-Based Verification
        # በ StaffService የተመዘገበውን የሰራተኛ ሮል ከ NGOStaff ሞዴል እናነባለን
        try:
            staff_profile = NGOStaff.objects.get(
                user=user, 
                ngo=user.ngo, 
                is_active=True # በ StaffService.update_staff_status የሚቀየር
            )
            
            # ሰርቪሱ በምዝገባ ወቅት የሰጠውን ሮል እዚህ ጋር እናረጋግጣለን
            if staff_profile.staff_role == C.ROLES['ACCOUNTANT']:
                return True
            
            raise PermissionDeniedError(
                detail=self.message,
                code="accountant_role_required"
            )

        except NGOStaff.DoesNotExist:
            # ሰራተኛው በ StaffService ካልተመዘገበ ወይም ከተሰረዘ
            return False

# ==========================================
# 4. SECURITY & RELIABILITY GUARDS
# ==========================================
class IsMFAEnforced(permissions.BasePermission):
    """
    SRS Section 5.1.1-D & Profile/Staff Service Integration:
    በ ProfileService የተቀመጠውን የደህንነት ፖሊሲ ያስከብራል።
    በተለይ ለ NGO ሰራተኞች እና አድሚኖች MFA መኖሩን በር ላይ ሆኖ ያረጋግጣል።
    """

    message = "ይህንን ተግባር ለማከናወን ባለሁለት ደረጃ ማረጋገጫ (MFA) ማብራት አለብዎት።"

    def has_permission(self, request, view):
        user = request.user
        
        if not user.is_authenticated:
            return False

        # 1. MFA Enforced Check
        # በ ProfileService.toggle_mfa እና በ StaffService.add_staff 
        # ሰራተኛው mfa_enabled=True መደረጉን እናረጋግጣለን።
        if user.mfa_enabled:
            return True

        # 2. የደህንነት ፖሊሲ ጥሰት (Policy Violation)
        # ሰራተኛ ሆኖ MFA ካልበራ (ለምሳሌ በስህተት ቢጠፋ) ወዲያውኑ ይታገዳል
        raise PermissionDeniedError(
            detail=self.message,
            code="mfa_required_for_action"
        )
class FaydaCircuitBreaker(permissions.BasePermission):
    """
    SRS Section 5.2.1 & IdentityVerificationService Integration:
    የፋይዳ API መቆራረጥ ካጋጠመው፣ IdentityVerificationService ጋር ሳይደረስ 
    ጥያቄውን 'Fail Fast' በማድረግ ሲስተሙ እንዳይጨናነቅ ይከላከላል።
    """

    def has_permission(self, request, view):
        # 1. የ Circuit Breaker ሁኔታን ከ utils/cache መፈተሽ
        # በ IdentityVerificationService.upgrade_to_level_2 ላይ 
        # የተቀመጠውን ተመሳሳይ የጤንነት ፍተሻ (Health Check) ይጠቀማል።
        if check_fayda_circuit_breaker():
            return True

        # 2. ሰርቪሱ ዝግ ከሆነ ServiceUnavailableError (503) እንወረውራለን
        # ይህም በ IdentityVerificationService ላይ ካለው የስህተት አይነት ጋር ወጥ ነው።
        raise ServiceUnavailableError(
            detail="የፋይዳ ማረጋገጫ አገልግሎት ለጊዜው ስላልተገኘ እባክዎ ጥቂት ቆይተው ይሞክሩ።",
            code="fayda_service_unavailable"
        )
