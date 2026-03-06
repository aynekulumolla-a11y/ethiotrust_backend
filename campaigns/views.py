import logging
from rest_framework import viewsets, status, permissions, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
# Exceptions & Services
from core.exceptions import ComplianceError, IdentityError, PermissionDeniedError
from .models import Campaign, CampaignCategory, ProofOfDelivery, PodReport
from .serializers import CampaignCreateSerializer, ProofOfDeliverySerializer,PodReportSerializer, CampaignCategorySerializer
from .services import CampaignLifecycleService, CampaignApprovalService

# Permissions (ከሁለቱም ሞጁል የተውጣጡ)
from identity.permissions import (
    IsLevel2Verified, IsComplianceActive, IsMFAEnforced, 
    CanReviewCampaign, IsAccountantOnly, IsIdentityClean
)
from .permissions import IsCampaignOwner, IsAssociatedNGO

logger = logging.getLogger(__name__)

class CampaignViewSet(viewsets.ModelViewSet):
    """
    SRS 3.3 & 3.4: Campaign Lifecycle ViewSet.
    ካምፔይን መፍጠርን፣ ግምገማን (Review) እና የክፍያ ማረጋገጫን (PoD) በአንድ ላይ ይይዛል።
    """
    queryset = Campaign.objects.all().select_related('user', 'ngo', 'category')
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'category', 'ngo']
    search_fields = ['title', 'description']
    ordering_fields = ['created_at', 'goal_amount']

    def get_serializer_class(self):
        if self.action == 'upload_pod':
            return ProofOfDeliverySerializer
        return CampaignCreateSerializer

    def get_permissions(self):
        """
        እንደየ ተግባሩ (Action) የደህንነት እና የፐርሚሽን ህጎችን መገደብ።
        """
        # 1. ካምፔይን ለመፍጠር (Create)
        if self.action == 'create':
            return [
                permissions.IsAuthenticated(), 
                IsLevel2Verified(),      # Fayda ቼክ
                IsIdentityClean(),       # Blacklist ቼክ
                IsComplianceActive()     # NGO እግድ ቼክ
            ]

        # 2. ለግምገማ ስራዎች (Claim, Approve, Reject)
        if self.action in ['claim', 'approve', 'reject']:
            return [
                permissions.IsAuthenticated(), 
                IsMFAEnforced(),         # የደህንነት ፖሊሲ
                CanReviewCampaign(),     # Reviewer Role ቼክ
                IsAssociatedNGO()        # Tenant Isolation
            ]

        # 3. ለ PoD መጫን (Accountant ስራ)
        if self.action == 'upload_pod':
            return [
                permissions.IsAuthenticated(), 
                IsMFAEnforced(), 
                IsAccountantOnly(),      # Accountant Role ቼክ
                IsAssociatedNGO()
            ]

        # 4. ለማሻሻል ወይም ለመሰረዝ (Update/Delete)
        if self.action in ['update', 'partial_update', 'destroy']:
            return [permissions.IsAuthenticated(), IsCampaignOwner()]

        # 5. ለማየት (List/Retrieve)
        return [permissions.AllowAny()]

    # --- 1. User Action: Create Campaign ---
    def create(self, request, *args, **kwargs):
        """UC-01: አዲስ ካምፔይን መፍጠር (ከነማስረጃው)"""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        try:
            campaign = CampaignLifecycleService.initiate_campaign(
                user=request.user,
                campaign_data=serializer.validated_data,
                evidences_data=request.data.get('evidences', [])
            )
            return Response(
                {"message": "ካምፔይኑ በተሳካ ሁኔታ ተፈጥሮ ለሪቪው ቀርቧል።", "id": campaign.id},
                status=status.HTTP_201_CREATED
            )
        except (IdentityError, ComplianceError) as e:
            # በ core/exceptions.py መሰረት ወጥ የሆነ ስህተት ይመልሳል
            raise e

    # --- 2. NGO Staff: Claim Campaign ---
    @action(detail=True, methods=['post'], url_path='claim')
    def claim(self, request, pk=None):
        """ሪቪውየሩ ካምፔይኑን 'የኔ ነው' ብሎ የሚይዝበት"""
        try:
            CampaignApprovalService.claim_campaign(pk, request.user)
            return Response({"message": "ካምፔይኑን ለመገምገም ተረክበዋል።"})
        except ComplianceError as e:
            raise e

    # --- 3. NGO Staff: Approve/Reject ---
    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        """ካምፔይኑን ወደ LIVE መቀየር"""
        try:
            CampaignApprovalService.approve_campaign(pk, request.user)
            return Response({"message": "ካምፔይኑ ጸድቋል፣ አሁን ልገሳ መቀበል ይችላል።"})
        except (ComplianceError, PermissionDeniedError) as e:
            raise e

    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, pk=None):
        """ካምፔይኑን ውድቅ ማድረግ"""
        reason = request.data.get('reason')
        if not reason:
            return Response({"error": "ውድቅ የተደረገበት ምክንያት መገለጽ አለበት።"}, status=400)
        
        try:
            CampaignApprovalService.reject_campaign(pk, request.user, reason)
            return Response({"message": "ካምፔይኑ ውድቅ ተደርጓል።"})
        except PermissionDeniedError as e:
            raise e

    # --- 4. NGO Accountant: Upload PoD ---
    @action(detail=True, methods=['post'], url_path='upload-pod')
    def upload_pod(self, request, pk=None):
        """ካምፔይኑ ሲጠናቀቅ ደረሰኝ መጫኛ"""
        # get_object() ራሱ IsAssociatedNGO-ን ቼክ ያደርጋል
        campaign = self.get_object() 
        pod_file = request.FILES.get('file')
        
        if not pod_file:
            return Response({"error": "የማስረጃ ፋይሉ አልተያያዘም።"}, status=400)

        try:
            CampaignLifecycleService.handle_pod_upload(campaign, request.user, pod_file)
            return Response({"message": "የክፍያ ማረጋገጫው በተሳካ ሁኔታ ተጭኗል። ድርጅቱ ከእግድ ነጻ ሆኗል።"})
        except (PermissionDeniedError, ComplianceError) as e:
            raise e

class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """
    SRS 3.1.2: Category & Requirements Discovery.
    ይህ ክፍል ተጠቃሚዎች ያሉትን ዘርፎች (Sectors) እና የግዴታ ሰነዶችን 
    ለይተው እንዲያውቁ ይረዳል።
    """
    
    # Optimization: prefetch_related የዳታቤዝ 'Round-trip' ይቀንሳል
    queryset = CampaignCategory.objects.filter(is_active=True).prefetch_related('requirements')
    serializer_class = CampaignCategorySerializer
    
    # Filtering & Search: ተጠቃሚዎች በቀላሉ ዘርፎችን እንዲያገኙ
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'description']
    ordering = ['name'] # በፊደል ተራ እንዲቀመጡ

    def get_permissions(self):
        """
        መረጃውን ለማንኛውም ተጠቃሚ (Guest, Donor, Campaigner) ክፍት እናደርጋለን።
        """
        return [permissions.AllowAny()]
    # ማሳሰቢያ፡ ReadOnlyModelViewSet በመሆኑ Create/Update/Delete አይፈቅድም።
class ComplianceViewSet(viewsets.GenericViewSet):
    """
    SRS 3.4.2.7: PoD Public Auditing & Reporting.
    ተጠቃሚዎች በ NGO ማስረጃዎች (PoD) ላይ ጥርጣሬ ካላቸው ሪፖርት የሚያደርጉበት ማዕከል።
    ይህ የሲስተሙን ተጠያቂነት (Accountability) የሚያረጋግጥ ወሳኝ ክፍል ነው።
    """
    serializer_class = PodReportSerializer
    queryset = ProofOfDelivery.objects.all()

    def get_permissions(self):
        """
        ሪፖርት ለማድረግ ተጠቃሚው የግድ መግባት (Authenticated መሆን) አለበት።
        ምርመራ ለመፈተሽ ግን ለማንኛውም ሰው ክፍት ነው።
        """
        if self.action == 'report_pod':
            return [permissions.IsAuthenticated()]
        return [permissions.AllowAny()]

    @action(detail=False, methods=['post'], url_path='report-pod')
    def report_pod(self, request):
        """
        በ NGO ማስረጃ (Proof of Delivery) ላይ ቅሬታ ማቅረቢያ።
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        try:
            # ሪፖርቱን መመዝገብ (Serializer ውስጥ ያለውን create() ይጠራዋል)
            report = serializer.save()
            
            # ራስ-ሰር ምርመራ ማስጀመር (Automated Investigation Trigger)
            # የሪፖርት ብዛት ከ 5 በላይ ከሆነ ማስረጃው ለጊዜው ታግዶ ምርመራ ይጀመርበታል
            pod = report.pod
            if pod.report_count >= 5 and not pod.is_under_investigation:
                pod.is_under_investigation = True
                pod.save(update_fields=['is_under_investigation'])
                logger.warning(f"SECURITY ALERT: PoD {pod.id} is now UNDER INVESTIGATION due to multiple user reports.")

            return Response({
                "status": "success",
                "message": "ሪፖርትዎ ደርሶናል። ጥቆማውን በቅርብ እንመረምራለን።",
                "report_id": report.id
            }, status=status.HTTP_201_CREATED)

        except ComplianceError as e:
            # core.exceptions ራሱ ትክክለኛውን status_code እና message ይይዛል
            raise e

    @action(detail=True, methods=['get'], url_path='investigation-status')
    def check_investigation_status(self, request, pk=None):
        """
        አንድ PoD በምርመራ ላይ መሆን አለመሆኑን ለህዝብ ግልጽ ማድረጊያ።
        """
        pod = self.get_object() # 404 በራሱ ይይዛል
        return Response({
            "pod_id": pod.id,
            "campaign_title": pod.campaign.title,
            "is_under_investigation": pod.is_under_investigation,
            "report_count": pod.report_count,
            "current_status": "Under Investigation" if pod.is_under_investigation else "Verified/Active"
        })