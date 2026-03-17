from rest_framework import permissions

class IsCampaignOwner(permissions.BasePermission):
    
    def has_object_permission(self, request, view, obj):
        # 1. Superusers have full access
        if request.user.is_superuser:
            return True
            
        # 2. Campaign owners can assess their own campaigns
        return obj.user == request.user

