import logging
from rest_framework import viewsets, status, permissions, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
# Exceptions & Services
from core.exceptions import ComplianceError, IdentityError, PermissionDeniedError
from .models import Campaign, CampaignCategory, ProofOfDelivery, PodReport,CategoryRequirement
from .serializers import CampaignCreateSerializer, ProofOfDeliverySerializer,PodReportSerializer, CampaignCategorySerializer, CampaignDetailSerializer
from .services import CampaignLifecycleService, CampaignApprovalService
from core import constants as C
from .schema import campaign_viewset_schema,compliance_viewset_schema,category_viewset_schema
# Permissions (ከሁለቱም ሞጁል የተውጣጡ)
from identity.permissions import (
    IsLevel2Verified, IsComplianceActive, IsMFAEnforced, 
    CanReviewCampaign, IsAccountantOnly, IsIdentityClean,IsTenantMember
    
)
from .permissions import IsCampaignOwner, IsAssociatedNGO

logger = logging.getLogger(__name__)

@campaign_viewset_schema
class CampaignViewSet(viewsets.ModelViewSet):
    """
    SRS 3.3 & 3.4: Campaign Lifecycle ViewSet.
    ካምፔይን መፍጠርን፣ ግምገማን (Review) እና የክፍያ ማረጋገጫን (PoD) በአንድ ላይ ይይዛል።
    """
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'category', 'ngo']
    search_fields = ['title', 'description']
    ordering_fields = ['created_at', 'goal_amount']
    def get_queryset(self):
        user = self.request.user
        # Optimization: ሁሉንም አስፈላጊ ግንኙነቶች አንድ ላይ ማምጣት (N+1 query ለመከላከል)
        queryset = Campaign.objects.all().select_related('user', 'ngo', 'category')

        # 1. ዩዘሩ Login ካላደረገ (Anonymous): 'LIVE' የሆኑትን ብቻ ያያል
        if not user.is_authenticated:
            return queryset.filter(status=C.CAMPAIGN_STATUS['LIVE'])

        # 2. የ NGO ሪቪውየር (Reviewer) ከሆነ፡
        # - የራሱ NGO የሆኑትን ብቻ
        # - ኦሲአር (OCR) ያለፉትን (OCR_VERIFIED) ወይም ጥርጣሬ ያለባቸውን (PENDING_MANUAL)
        if hasattr(user, 'role') and user.role == C.ROLES['REVIEWER']:
            return queryset.filter(
                ngo=user.ngo, 
                status__in=[C.CAMPAIGN_STATUS['OCR_VERIFIED'], C.CAMPAIGN_STATUS['PENDING_MANUAL']]
            ).order_index('-created_at')

        # 3. የ NGO አካውንታንት (Accountant) ከሆነ፡
        # - የራሱ NGO የሆኑትን ብቻ
        # - የተጠናቀቁ (COMPLETED) ወይም ክፍያ የተፈጸመላቸውን (POD_SUBMITTED)
        if hasattr(user, 'role') and user.role == C.ROLES['ACCOUNTANT']:
            return queryset.filter(
                ngo=user.ngo, 
                status__in=[C.CAMPAIGN_STATUS['COMPLETED'], C.CAMPAIGN_STATUS['LIVE']]
            )

        # 4. ተራ ዩዘር (Owner/Donor) ከሆነ፡
        # - የራሱን ካምፔይኖች (ሁኔታቸው ምንም ይሁን ምን)
        # - ሌሎችን 'LIVE' የሆኑትን ብቻ
        from django.db.models import Q
        return queryset.filter(
            Q(user=user) | Q(status=C.CAMPAIGN_STATUS['LIVE'])
        ).distinct().order_by('-created_at')

    def get_serializer_class(self):
        """
        እንደ ተግባሩ (Action) ተገቢውን ሴሪያላይዘር መምረጥ።
        """
        # 1. አንድን ካምፔይን በዝርዝር ለማየት (Retrieve)
        # ሪቪውየሩ የ OCR ውጤቶችን (Score, Fraud flags) እንዲያይ ይረዳዋል
        if self.action == 'retrieve':
            return CampaignDetailSerializer
            
        # 2. PoD ለመጫን (Accountant ብቻ)
        if self.action == 'upload_pod':
            return ProofOfDeliverySerializer
            
        # 3. አዲስ ለመፍጠር (Create)
        if self.action == 'create':
            return CampaignCreateSerializer
            
        # 4. ለዝርዝር (List) እይታ
        return CampaignCreateSerializer
    def get_permissions(self):
        """
        እንደየ ተግባሩ (Action) የደህንነት እና የፐርሚሽን ህጎችን መገደብ።
        """
        # 1. ካምፔይን ለመፍጠር (Create)
        if self.action == 'create':
            return [
                permissions.IsAuthenticated(), 
                IsLevel2Verified(),
                IsIdentityClean(),
                IsComplianceActive()
            ]

        # 2. ለግምገማ ስራዎች (Claim, Approve, Reject) + ዝርዝር ለማየት (Retrieve)
        # ሪቪውየሩ አንድን ካምፔይን ሲከፍት (Retrieve) የራሱ NGO መሆኑን ቼክ ማድረግ አለብን
        if self.action in ['claim', 'approve', 'reject', 'retrieve']:
            # ዩዘሩ ተራ ዩዘር (Anonymous) ከሆነ retrieve እንዲያደርግ AllowAny እንፈቅዳለን
            # ነገር ግን NGO Staff ከሆነ IsAssociatedNGO ይገደብበታል
            if self.request.user.is_authenticated and hasattr(self.request.user, 'role'):
                if self.request.user.role in [C.ROLES['REVIEWER'], C.ROLES['ACCOUNTANT']]:
                    return [permissions.IsAuthenticated(), IsMFAEnforced(),IsTenantMember()]
            
            # ለተራ ተመልካች (Donor)
            if self.action == 'retrieve':
                return [permissions.AllowAny()]
                
            return [permissions.IsAuthenticated(), CanReviewCampaign()]

        # 3. ለ PoD መጫን (Accountant ስራ)
        if self.action == 'upload_pod':
            return [
                permissions.IsAuthenticated(), 
                IsMFAEnforced(), 
                IsAccountantOnly(), 
                IsTenantMember()
            ]

        # 4. ለማሻሻል ወይም ለመሰረዝ (Update/Delete)
        if self.action in ['update', 'partial_update', 'destroy']:
            return [permissions.IsAuthenticated(), IsCampaignOwner()]

        # 5. ለማየት (List)
        return [permissions.AllowAny()]
    
    def create(self, request, *args, **kwargs):
        """UC-01: አዲስ ካምፔይን መፍጠር (ከነማስረጃው)"""
        # 1. መሰረታዊ ዳታውን አረጋግጥ
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # 2. ፋይሎችን እና Requirement IDዎችን ሰብስብ
        files = request.FILES.getlist('evidences_files[]') or request.FILES.getlist('evidences_files')
        req_ids = request.data.getlist('evidences_requirements[]') or request.data.getlist('evidences_requirements')
        
        # ሀ. የብዛት ንጽጽር (Strict Check)
        if len(files) != len(req_ids):
            return Response(
                {"error": f"የፋይሎች ብዛት ({len(files)}) እና የሰነድ መለያዎች ብዛት ({len(req_ids)}) እኩል መሆን አለበት።"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 3. Validation: ካቴጎሪውን እና መስፈርቶቹን መለየት
        category = serializer.validated_data.get('category')
        valid_req_ids_for_cat = category.requirements.values_list('id', flat=True)
        mandatory_docs = category.requirements.filter(is_mandatory=True)
        
        try:
            submitted_req_ids = [int(i) for i in req_ids]
        except ValueError:
            return Response({"error": "Requirement IDs must be numbers"}, status=400)
        
        # ለ. የመጡት IDs የዚህ ካቴጎሪ መሆናቸውን ማረጋገጥ
        for s_id in submitted_req_ids:
            if s_id not in valid_req_ids_for_cat:
                return Response(
                    {"error": f"ID {s_id} ለተመረጠው የካምፔይን ዘርፍ ትክክለኛ መስፈርት አይደለም።"},
                    status=400
                )

        # ሐ. የግዴታ ሰነድ መላኩን ማረጋገጥ
        for m_req in mandatory_docs:
            if m_req.id not in submitted_req_ids:
                return Response(
                    {"detail": f"የግዴታ ሰነድ ጎድሏል፦ {m_req.document_name}"},
                    status=status.HTTP_422_UNPROCESSABLE_ENTITY
                )

        # 4. ዳታውን ለ Service Layer አዘጋጅ
        evidences_data = []
        for i in range(len(files)):
            evidences_data.append({
                'requirement': CategoryRequirement.objects.get(id=submitted_req_ids[i]),
                'file': files[i]
            })

        # 5. ወደ Service Layer አስተላልፍ
        try:
            campaign = CampaignLifecycleService.initiate_campaign(
                user=request.user,
                campaign_data=serializer.validated_data,
                evidences_data=evidences_data
            )
            
            return Response(
                {
                    "message": "ካምፔይኑ በተሳካ ሁኔታ ተፈጥሮ ለሪቪው ቀርቧል።", 
                    "id": campaign.id,
                    "ocr_status": "Processing Started"
                },
                status=status.HTTP_201_CREATED
            )
        except Exception as e:
            logger.error(f"Campaign creation error: {str(e)}")
            return Response({"error": "ካምፔይኑን መፍጠር አልተቻለም። እባክዎ ደግመው ይሞክሩ።"}, status=400)
    # --- 2. NGO Staff: Claim Campaign ---
    @action(detail=True, methods=['post'], url_path='claim')
    def claim(self, request, pk=None):
        """ሪቪውየሩ ካምፔይኑን 'የኔ ነው' ብሎ የሚይዝበት"""
        try:
            campaign = CampaignApprovalService.claim_campaign(pk, request.user)
            return Response({
                "message": "ካምፔይኑን ለመገምገም ተረክበዋል።",
                "status": campaign.status,
                "assigned_to": campaign.assigned_to.email
            }, status=status.HTTP_200_OK)
        except ComplianceError as e:
            # የራሳችንን Exception Handler ካለን በቀጥታ raise ማድረግ ይቻላል
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    # --- 3. NGO Staff: Approve/Reject ---
    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        """ካምፔይኑን ወደ LIVE መቀየር"""
        try:
            campaign = CampaignApprovalService.approve_campaign(pk, request.user)
            return Response({
                "message": "ካምፔይኑ ጸድቋል፣ አሁን ልገሳ መቀበል ይችላል።",
                "status": campaign.status,
                "approved_at": campaign.approved_at
            }, status=status.HTTP_200_OK)
        except (ComplianceError, PermissionDeniedError) as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, pk=None):
        """ካምፔይኑን ውድቅ ማድረግ"""
        reason = request.data.get('reason')
        if not reason:
            return Response({"error": "ውድቅ የተደረገበት ምክንያት መገለጽ አለበት።"}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            campaign = CampaignApprovalService.reject_campaign(pk, request.user, reason)
            return Response({
                "message": "ካምፔይኑ ውድቅ ተደርጓል።",
                "status": campaign.status,
                "rejection_reason": campaign.rejection_reason
            }, status=status.HTTP_200_OK)
        except PermissionDeniedError as e:
            return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)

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

@category_viewset_schema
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

@compliance_viewset_schema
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