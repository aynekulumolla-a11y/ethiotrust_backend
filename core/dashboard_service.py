"""
Dashboard Service Layer for EthioTrust.

Provides unified statistical data for Super-Admins and NGO-Admins.
Handles complex aggregations for financial, identity, and compliance tracking.
"""

from django.db.models import Count, Q, Sum, Avg, F
from django.utils import timezone
from datetime import timedelta
from identity.models import User, NGO, NGOStaff, NGOBlacklist
from campaigns.models import Campaign, CampaignCategory, ProofOfDelivery
from payments.models import Donation, SplitTransaction
from audit.models import RiskAlert, ComplianceAudit
from core import constants as C
class IdentityDashboardService:
    """Handles identity-related metrics and trust-level distribution."""

    @staticmethod
    def get_system_wide_identity_stats():
        now = timezone.now()
        thirty_days_ago = now - timedelta(days=30)
        total_users = User.objects.count()

        return {
            "segmentation": {
                "total_users": total_users,
                "verified_users": User.objects.filter(trust_level=C.TRUST_LEVELS['VERIFIED']).count(),
                "banned_users": User.objects.filter(is_banned=True).count(),
            },
            "ngo_overview": {
                "total_ngos": NGO.objects.count(),
                "locked_ngos": NGO.objects.filter(is_locked=True).count(),
                "active_ngos": NGO.objects.filter(is_locked=False, is_active=True).count(),
            },
            "growth_30d": {
                "new_users": User.objects.filter(created_at__gte=thirty_days_ago).count(),
                "new_ngos": NGO.objects.filter(created_at__gte=thirty_days_ago).count(),
            },
            "security": {
                "mfa_adoption_rate": round((User.objects.filter(mfa_enabled=True).count() / total_users * 100), 2) if total_users > 0 else 0
            }
        }

    @staticmethod
    def get_ngo_specific_stats(ngo):
        """Stats specifically for an NGO's internal management."""
        return {
            "staff_metrics": {
                "total_staff": NGOStaff.objects.filter(ngo=ngo).count(),
                "active_staff": NGOStaff.objects.filter(ngo=ngo, is_active=True).count(),
            },
            "risk_management": {
                "my_blacklisted_users_count": NGOBlacklist.objects.filter(ngo=ngo).count(),
                "is_institutionally_locked": ngo.is_locked,
            }
        }
class CampaignDashboardService:
    """Analyzes campaign performance, impact, and compliance."""

    @staticmethod
    def get_global_campaign_stats():
        return {
            "status_overview": {
                "live": Campaign.objects.filter(status=C.CAMPAIGN_STATUS['LIVE']).count(),
                "pending_review": Campaign.objects.filter(
                    status__in=[C.CAMPAIGN_STATUS['PENDING'], C.CAMPAIGN_STATUS['PENDING_MANUAL']]
                ).count(),
                "completed": Campaign.objects.filter(status=C.CAMPAIGN_STATUS['COMPLETED']).count(),
            },
            "impact_by_category": list(CampaignCategory.objects.annotate(
                campaign_count=Count('campaign'),
                total_raised=Sum('campaign__current_balance')
            ).values('name', 'campaign_count', 'total_raised')),
            "compliance": {
                "pods_submitted": ProofOfDelivery.objects.count(),
                "missing_pods": Campaign.objects.filter(
                    status=C.CAMPAIGN_STATUS['COMPLETED'], 
                    pod_submitted=False
                ).count(),
            }
        }

    @staticmethod
    def get_ngo_campaign_performance(ngo):
        """Measures how efficiently an NGO manages its campaigns."""
        avg_review_time = Campaign.objects.filter(
            ngo=ngo, 
            status=C.CAMPAIGN_STATUS['LIVE'],
            review_started_at__isnull=False,
            approved_at__isnull=False
        ).annotate(
            duration=F('approved_at') - F('review_started_at')
        ).aggregate(Avg('duration'))

        return {
            "active_campaigns": Campaign.objects.filter(ngo=ngo, status=C.CAMPAIGN_STATUS['LIVE']).count(),
            "average_approval_speed": avg_review_time['duration__avg'],
            "high_risk_flags": Campaign.objects.filter(ngo=ngo, is_high_risk=True).count(),
            "tasks_pending_action": Campaign.objects.filter(
                ngo=ngo, 
                status=C.CAMPAIGN_STATUS['PENDING_MANUAL']
            ).count(),
        }
class DashboardSummaryService:
    """The primary entry point for the Dashboard API View."""

    @staticmethod
    def get_super_admin_summary():
        now = timezone.now()
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0)
        
        return {
            "platform_health": IdentityDashboardService.get_system_wide_identity_stats(),
            "financials": {
                "total_donations_etb": Donation.objects.filter(payment_status='SUCCESS').aggregate(Sum('amount'))['amount__sum'] or 0,
                "platform_revenue_etb": SplitTransaction.objects.aggregate(Sum('platform_fee_5'))['platform_fee_5__sum'] or 0,
                "monthly_donation_count": Donation.objects.filter(payment_status='SUCCESS', created_at__gte=start_of_month).count(),
            },
            "risk_center": {
                "high_priority_alerts": RiskAlert.objects.filter(risk_level='HIGH', resolution_status='OPEN').count(),
                "manual_reviews_queued": Campaign.objects.filter(status=C.CAMPAIGN_STATUS['PENDING_MANUAL']).count(),
                "recent_audits": list(ComplianceAudit.objects.select_related('ngo').order_by('-created_at')[:5].values(
                    'ngo__ngo_name', 'action_taken', 'reason'
                )),
            }
        }

    @staticmethod
    def get_ngo_admin_summary(ngo):
        my_campaigns = Campaign.objects.filter(ngo=ngo)
        
        return {
            "impact": {
                "total_raised_etb": my_campaigns.aggregate(Sum('current_balance'))['current_balance__sum'] or 0,
                "active_campaigns_count": my_campaigns.filter(status=C.CAMPAIGN_STATUS['LIVE']).count(),
                "average_goal_progress": my_campaigns.filter(status=C.CAMPAIGN_STATUS['LIVE']).aggregate(
                    progress=Avg((F('current_balance') / F('goal_amount')) * 100)
                )['progress'] or 0,
            },
            "alerts": {
                "pending_compliance_pods": my_campaigns.filter(status=C.CAMPAIGN_STATUS['COMPLETED'], pod_submitted=False).count(),
                "open_risk_alerts": RiskAlert.objects.filter(campaign__ngo=ngo, resolution_status='OPEN').count(),
                "account_status_locked": ngo.is_locked,
            },
            "top_donors": list(Donation.objects.filter(campaign__ngo=ngo, payment_status='SUCCESS', is_anonymous=False)
                         .values(full_name=F('user__full_name'))
                         .annotate(total_contributed=Sum('amount'))
                         .order_by('-total_contributed')[:5])
        }