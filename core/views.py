from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from .schema import dashboard_summary_schema
from rest_framework import status
from django.utils.decorators import method_decorator

# ሰርቪሶቹን እና ኮንስታንትስ እናስገባለን
from .dashboard_service import (
    DashboardSummaryService, 
    IdentityDashboardService, 
    CampaignDashboardService
)
from core import constants as C

class DashboardSummaryAPIView(APIView):
    """
    Unified Dashboard API:
    ከአራቱም ሞጁሎች የተውጣጡ ወሳኝ መረጃዎችን በአንድ ሪፖርት ያቀርባል።
    """
    permission_classes = [IsAuthenticated]

    @dashboard_summary_schema
    def get(self, request):
        user = request.user
        dashboard_data = {}

        try:
            # 1. ለ Super-Admin (EthioTrust ባለቤቶች)
            if user.is_superuser:
                dashboard_data = {
                    "overview": DashboardSummaryService.get_super_admin_summary(),
                    "identity_deep_dive": IdentityDashboardService.get_system_wide_identity_stats(),
                    "campaign_deep_dive": CampaignDashboardService.get_global_campaign_stats(),
                    "user_role": "SUPER_ADMIN"
                }

            # 2. ለ NGO Admin (የድርጅት አስተዳዳሪ)
            elif hasattr(user, 'ngo') and user.role == C.ROLES['NGO_ADMIN']:
                ngo = user.ngo
                dashboard_data = {
                    "overview": DashboardSummaryService.get_ngo_admin_summary(ngo),
                    "staff_stats": IdentityDashboardService.get_ngo_specific_stats(ngo),
                    "campaign_performance": CampaignDashboardService.get_ngo_campaign_performance(ngo),
                    "ngo_name": ngo.ngo_name,
                    "user_role": "NGO_ADMIN"
                }

            # 3. ለ NGO Staff (Reviewer ወይም Accountant)
            elif hasattr(user, 'ngo'):
                ngo = user.ngo
                # ሰራተኞች ሁሉንም የፋይናንስ ሰመሪ ላያዩ ስለሚችሉ የተወሰነ ዳታ እንሰጣቸዋለን
                dashboard_data = {
                    "ngo_status": {
                        "is_locked": ngo.is_locked,
                        "ngo_name": ngo.ngo_name
                    },
                    "tasks": {
                        "pending_my_action": CampaignDashboardService.get_ngo_campaign_performance(ngo).get('pending_my_action'),
                        "active_campaigns": CampaignDashboardService.get_ngo_campaign_performance(ngo).get('my_active_campaigns'),
                    },
                    "user_role": user.role
                }

            else:
                return Response(
                    {"error": "የዳሽቦርድ መረጃ ለማየት ፈቃድ የለዎትም።"}, 
                    status=status.HTTP_403_FORBIDDEN
                )

            return Response(dashboard_data, status=status.HTTP_200_OK)

        except Exception as e:
            # ለደህንነት ሲባል ዝርዝር ስህተቱን በሎግ መያዝ ይሻላል
            return Response(
                {"error": "የዳሽቦርድ መረጃዎችን ማሰባሰብ አልተቻለም።", "details": str(e)}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )