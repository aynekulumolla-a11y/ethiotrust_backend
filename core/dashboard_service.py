from django.db.models import Count, Q,Sum, Avg, F
from django.utils import timezone
from datetime import timedelta
from identity.models import User, NGO, NGOStaff, NGOBlacklist
from campaigns.models import Campaign, CampaignCategory, ProofOfDelivery
from payments.models import Donation, SplitTransaction
from audit.models import RiskAlert, ComplianceAudit
from core import constants as C

class IdentityDashboardService:
    """
    ለዳሽቦርድ የሚሆኑ የኢደንቲቲ እና የኮምፕላያንስ ዳታዎችን ያጠቃልላል።
    """

    @staticmethod
    def get_system_wide_identity_stats():
        """
        ለ Super-Admin የሚሆን አጠቃላይ የሲስተም ስታቲስቲክስ።
        """
        now = timezone.now()
        thirty_days_ago = now - timedelta(days=30)

        stats = {
            # 1. User Segmentation
            "total_users": User.objects.count(),
            "verified_users": User.objects.filter(trust_level=C.TRUST_LEVELS['VERIFIED']).count(),
            "banned_users": User.objects.filter(is_banned=True).count(),
            
            # 2. NGO Overview
            "total_ngos": NGO.objects.count(),
            "locked_ngos": NGO.objects.filter(is_locked=True).count(),
            "active_ngos": NGO.objects.filter(is_locked=False, is_active=True).count(),

            # 3. Growth Metrics (ባለፉት 30 ቀናት የተመዘገቡ)
            "new_users_30d": User.objects.filter(created_at__gte=thirty_days_ago).count(),
            "new_ngos_30d": NGO.objects.filter(created_at__gte=thirty_days_ago).count(),

            # 4. Security Highlights
            "mfa_adoption_rate": (
                User.objects.filter(mfa_enabled=True).count() / User.objects.count() * 100 
                if User.objects.exists() else 0
            )
        }
        return stats

    @staticmethod
    def get_ngo_specific_stats(ngo):
        """
        ለአንድ የተወሰነ NGO Admin የሚታይ የሰራተኞች እና የሪስክ ሰመሪ።
        """
        return {
            "staff_count": NGOStaff.objects.filter(ngo=ngo).count(),
            "active_staff": NGOStaff.objects.filter(ngo=ngo, is_active=True).count(),
            "my_blacklisted_users": NGOBlacklist.objects.filter(ngo=ngo).count(),
            "is_institutionally_locked": ngo.is_locked,
        }
class CampaignDashboardService:
    """
    የካምፔይኖችን እንቅስቃሴ እና ውጤታማነት የሚለካ ሰርቪስ።
    """

    @staticmethod
    def get_global_campaign_stats():
        """
        ለ Super-Admin፡ አጠቃላይ የሲስተሙ የካምፔይን ሁኔታ።
        """
        return {
            # 1. Status Overview
            "live_campaigns": Campaign.objects.filter(status=C.CAMPAIGN_STATUS['LIVE']).count(),
            "pending_review": Campaign.objects.filter(
                status__in=[C.CAMPAIGN_STATUS['PENDING'], C.CAMPAIGN_STATUS['PENDING_MANUAL']]
            ).count(),
            "completed_success": Campaign.objects.filter(status=C.CAMPAIGN_STATUS['COMPLETED']).count(),

            # 2. Impact by Category (የትኛው ዘርፍ ብዙ ልገሳ አገኘ?)
            "category_distribution": CampaignCategory.objects.annotate(
                campaign_count=Count('campaign'),
                total_raised=Sum('campaign__current_balance')
            ).values('name', 'campaign_count', 'total_raised'),

            # 3. Compliance Stats (PoD አፈጻጸም)
            "total_pods_submitted": ProofOfDelivery.objects.count(),
            "campaigns_missing_pod": Campaign.objects.filter(
                status=C.CAMPAIGN_STATUS['COMPLETED'], 
                pod_submitted=False
            ).count(),
        }

    @staticmethod
    def get_ngo_campaign_performance(ngo):
        """
        ለ NGO Admin፡ ድርጅቱ ካምፔይኖችን የመገምገም ብቃቱ ምን ይመስላል?
        """
        # አማካይ የሪቪው ሰዓት (Review Started -> Approved)
        avg_review_time = Campaign.objects.filter(
            ngo=ngo, 
            status=C.CAMPAIGN_STATUS['LIVE'],
            review_started_at__isnull=False,
            approved_at__isnull=False
        ).annotate(
            duration=F('approved_at') - F('review_started_at')
        ).aggregate(Avg('duration'))

        return {
            "my_active_campaigns": Campaign.objects.filter(ngo=ngo, status=C.CAMPAIGN_STATUS['LIVE']).count(),
            "average_approval_time": avg_review_time['duration__avg'],
            "flagged_high_risk": Campaign.objects.filter(ngo=ngo, is_high_risk=True).count(),
            "pending_my_action": Campaign.objects.filter(
                ngo=ngo, 
                status=C.CAMPAIGN_STATUS['PENDING_MANUAL']
            ).count(),
        }
class DashboardSummaryService:
    """
    ይህ ብቸኛው እና የመጨረሻው የ Dashboard Summary ክላስ ነው።
    ሁለቱን ተመሳሳይ ስም ያላቸውን ሰብስቦ የፋይናንስ እና የሪስክ ዳታን ይይዛል።
    """

    @staticmethod
    def get_super_admin_summary():
        now = timezone.now()
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0)
        
        return {
            "platform_health": {
                "total_users": User.objects.count(),
                "verified_donors": User.objects.filter(trust_level=C.TRUST_LEVELS['VERIFIED']).count(),
                "active_ngos": NGO.objects.filter(is_active=True, is_locked=False).count(),
                "locked_ngos": NGO.objects.filter(is_locked=True).count(),
            },
            "financials": {
                "total_donations_etb": Donation.objects.filter(payment_status='SUCCESS').aggregate(Sum('amount'))['amount__sum'] or 0,
                "total_platform_fees": SplitTransaction.objects.aggregate(Sum('platform_fee_5'))['platform_fee_5__sum'] or 0,
                "donations_this_month": Donation.objects.filter(payment_status='SUCCESS', created_at__gte=start_of_month).count(),
            },
            "risk_center": {
                "open_alerts_high": RiskAlert.objects.filter(risk_level='HIGH', resolution_status='OPEN').count(),
                "pending_reviews": Campaign.objects.filter(status=C.CAMPAIGN_STATUS['PENDING_MANUAL']).count(),
                "compliance_history": ComplianceAudit.objects.order_by('-created_at')[:5].values('ngo__ngo_name', 'action_taken', 'reason'),
            }
        }

    @staticmethod
    def get_ngo_admin_summary(ngo):
        my_campaigns = Campaign.objects.filter(ngo=ngo)
        
        return {
            "impact": {
                "total_raised": my_campaigns.aggregate(Sum('current_balance'))['current_balance__sum'] or 0,
                "active_campaigns": my_campaigns.filter(status=C.CAMPAIGN_STATUS['LIVE']).count(),
                "avg_progress": my_campaigns.filter(status=C.CAMPAIGN_STATUS['LIVE']).aggregate(
                    progress=Avg((F('current_balance') / F('goal_amount')) * 100)
                )['progress'] or 0,
            },
            "alerts": {
                "pending_pods": my_campaigns.filter(status=C.CAMPAIGN_STATUS['COMPLETED'], pod_submitted=False).count(),
                "risk_alerts": RiskAlert.objects.filter(campaign__ngo=ngo, resolution_status='OPEN').count(),
                "is_locked": ngo.is_locked,
            },
            "top_donors": Donation.objects.filter(campaign__ngo=ngo, payment_status='SUCCESS', is_anonymous=False)
                         .values(full_name=F('user__full_name')).annotate(total=Sum('amount')).order_by('-total')[:5]
        }