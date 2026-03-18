"""
Core Views for EthioTrust.

Provides a unified analytics dashboard that dynamically shifts content 
based on the authenticated user's permissions and organization context.
"""

import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status

from .schema import dashboard_summary_schema
from .dashboard_service import (
    DashboardSummaryService, 
    IdentityDashboardService, 
    CampaignDashboardService
)
from core import constants as C
from core.exceptions import PermissionDeniedError, EthioTrustException

# Initialize logger for production tracking
logger = logging.getLogger(__name__)

class DashboardSummaryAPIView(APIView):
    """
    Unified Dashboard API:
    Aggregates critical metrics from Identity, Campaigns, and Payments modules.
    """
    permission_classes = [IsAuthenticated]

    @dashboard_summary_schema
    def get(self, request):
        user = request.user
        dashboard_data = {
            "timestamp": status.HTTP_200_OK,
            "user_role": user.role if hasattr(user, 'role') else "SUPER_ADMIN",
            "data": {}
        }

        try:
            # 1. Access Logic: Super-Admin (System Owners)
            if user.is_superuser:
                dashboard_data["data"] = {
                    "overview": DashboardSummaryService.get_super_admin_summary(),
                    "identity_deep_dive": IdentityDashboardService.get_system_wide_identity_stats(),
                    "campaign_deep_dive": CampaignDashboardService.get_global_campaign_stats(),
                }
                dashboard_data["user_role"] = "SUPER_ADMIN"

            # 2. Access Logic: NGO Admin (Org Managers)
            elif hasattr(user, 'ngo') and user.role == C.ROLES['NGO_ADMIN']:
                ngo = user.ngo
                dashboard_data["data"] = {
                    "overview": DashboardSummaryService.get_ngo_admin_summary(ngo),
                    "staff_stats": IdentityDashboardService.get_ngo_specific_stats(ngo),
                    "campaign_performance": CampaignDashboardService.get_ngo_campaign_performance(ngo),
                    "ngo_name": ngo.ngo_name
                }

            # 3. Access Logic: NGO Staff (Reviewers/Accountants)
            elif hasattr(user, 'ngo'):
                ngo = user.ngo
                perf = CampaignDashboardService.get_ngo_campaign_performance(ngo)
                dashboard_data["data"] = {
                    "ngo_context": {
                        "is_locked": ngo.is_locked,
                        "ngo_name": ngo.ngo_name
                    },
                    "action_items": {
                        "pending_reviews": perf.get('tasks_pending_action'),
                        "active_campaigns": perf.get('active_campaigns'),
                    }
                }

            else:
                raise PermissionDeniedError(
                    detail="You do not have the required permissions to view dashboard data.",
                )

            return Response(dashboard_data, status=status.HTTP_200_OK)

        except PermissionDeniedError as e:
            raise e
        except Exception as e:
            logger.error(f"Dashboard aggregation error for user {user.id}: {str(e)}", exc_info=True)
            raise EthioTrustException(
                detail="Failed to retrieve dashboard metrics. Please try again later.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR
            )