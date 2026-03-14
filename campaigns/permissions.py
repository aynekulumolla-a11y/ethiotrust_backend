from rest_framework import permissions

class IsCampaignOwner(permissions.BasePermission):
    """
    ካምፔይኑን የፈጠረው ተጠቃሚ ብቻ እንዲያየው ወይም እንዲያስተካክለው መፍቀጃ።
    """
    def has_object_permission(self, request, view, obj):
        # 1. Superuser ከሆነ ሁሉንም ማየት ይችላል
        if request.user.is_superuser:
            return True
            
        # 2. የካምፔይኑ ባለቤት (user) እና ጥያቄ አቅራቢው አንድ መሆናቸውን ማረጋገጥ
        return obj.user == request.user

class IsAssociatedNGO(permissions.BasePermission):
    """
    ካምፔይኑ የተመደበለትን NGO ሰራተኛ ብቻ (Reviewer/Accountant) መፍቀጃ።
    """
    def has_object_permission(self, request, view, obj):
        if request.user.is_superuser:
            return True
        
        # ተጠቃሚው የ NGO ሰራተኛ መሆኑን እና ካምፔይኑ ለዚያ NGO የተላከ መሆኑን ማረጋገጥ
        return request.user.ngo == obj.ngo