import logging
from rest_framework import viewsets, status, permissions, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.db.models import Q

# Core & Services
from core.exceptions import ComplianceError, PermissionDeniedError
from core import constants as C
from .models import Campaign, CampaignCategory, CategoryRequirement, ProofOfDelivery
from .serializers import (
    CampaignCreateSerializer, ProofOfDeliverySerializer,
    CampaignCategorySerializer, CampaignDetailSerializer, PodReportSerializer
)
from .services import CampaignLifecycleService, CampaignApprovalService
from .schema import campaign_viewset_schema, category_viewset_schema, compliance_viewset_schema

# Identity & Campaign Permissions
from identity.permissions import (
    IsLevel2Verified, IsComplianceActive, IsMFAEnforced, 
    CanReviewCampaign, IsAccountantOnly, IsIdentityClean, IsTenantMember
)
from .permissions import IsCampaignOwner

logger = logging.getLogger(__name__)

@campaign_viewset_schema
class CampaignViewSet(viewsets.ModelViewSet):
    """
    SRS 3.3 & 3.4: Orchestrates the Campaign Lifecycle.
    Includes initiation, multi-stage approval (Review), and Proof of Delivery (PoD) workflows.
    """
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'category', 'ngo']
    search_fields = ['title', 'description']
    ordering_fields = ['created_at', 'goal_amount']

    def get_queryset(self):
        """
        Implements Dynamic Query Filtering based on User Roles and Ownership.
        Optimized with select_related to prevent N+1 query overhead.
        """
        user = self.request.user
        queryset = Campaign.objects.all().select_related('user', 'ngo', 'category')

        # 1. Anonymous Users: Can only browse 'LIVE' public campaigns
        if not user.is_authenticated:
            return queryset.filter(status=C.CAMPAIGN_STATUS['LIVE'])

        # 2. NGO Reviewers: Access to assigned NGO campaigns in verification stages
        if hasattr(user, 'role') and user.role == C.ROLES['REVIEWER']:
            return queryset.filter(
                ngo=user.ngo, 
                status__in=[C.CAMPAIGN_STATUS['OCR_VERIFIED'], C.CAMPAIGN_STATUS['PENDING_MANUAL']]
            ).order_by('-created_at')

        # 3. NGO Accountants: Access to completed/active campaigns for financial oversight
        if hasattr(user, 'role') and user.role == C.ROLES['ACCOUNTANT']:
            return queryset.filter(
                ngo=user.ngo, 
                status__in=[C.CAMPAIGN_STATUS['COMPLETED'], C.CAMPAIGN_STATUS['LIVE']]
            )

        # 4. Standard Users (Donors/Owners): See their own drafts + all public 'LIVE' campaigns
        return queryset.filter(
            Q(user=user) | Q(status=C.CAMPAIGN_STATUS['LIVE'])
        ).distinct().order_by('-created_at')

    def get_serializer_class(self):
        """
        Determines the appropriate serializer based on the current action.
        Ensures auditors receive high-fidelity data (OCR results) while public users see summaries.
        """
        if self.action == 'retrieve':
            return CampaignDetailSerializer
        if self.action == 'upload_pod':
            return ProofOfDeliverySerializer
        if self.action in ['create', 'list']:
            return CampaignCreateSerializer
        return CampaignCreateSerializer

    def get_permissions(self):
        """
        Enforces contextual security guards (MFA, Identity Verification, and Compliance checks).
        """
        # Creation Guards: Verification & Compliance status required
        if self.action == 'create':
            return [
                permissions.IsAuthenticated(), 
                IsLevel2Verified(),
                IsIdentityClean(),
                IsComplianceActive()
            ]

        # Audit & Review Guards: MFA and Tenant membership enforced for staff
        if self.action in ['claim', 'approve', 'reject', 'retrieve']:
            if self.request.user.is_authenticated and hasattr(self.request.user, 'role'):
                if self.request.user.role in [C.ROLES['REVIEWER'], C.ROLES['ACCOUNTANT']]:
                    return [permissions.IsAuthenticated(), IsMFAEnforced(), IsTenantMember()]
            
            if self.action == 'retrieve':
                return [permissions.AllowAny()]
            return [permissions.IsAuthenticated(), CanReviewCampaign()]

        # Financial Oversight: Restricted to Accountants
        if self.action == 'upload_pod':
            return [
                permissions.IsAuthenticated(), 
                IsMFAEnforced(), 
                IsAccountantOnly(), 
                IsTenantMember()
            ]

        # Ownership Guards for destructive actions
        if self.action in ['update', 'partial_update', 'destroy']:
            return [permissions.IsAuthenticated(), IsCampaignOwner()]

        return [permissions.AllowAny()]
    
    
    def create(self, request, *args, **kwargs):
        """
        UC-01: Create New Campaign with Evidences.
        Handles multipart/form-data with strict validation of files against requirements.
        """
        # 1. Validate basic campaign metadata
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # 2. Extract files and requirement IDs from multipart data
        files = request.FILES.getlist('evidences_files[]') or request.FILES.getlist('evidences_files')
        req_ids = request.data.getlist('evidences_requirements[]') or request.data.getlist('evidences_requirements')
        
        # A. Integrity Check: Ensure every file has a matching requirement ID
        if len(files) != len(req_ids):
            return Response(
                {"error": f"Mismatch: Received {len(files)} files and {len(req_ids)} requirement IDs."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 3. Contextual Validation: Category-specific requirements
        category = serializer.validated_data.get('category')
        valid_req_ids_for_cat = category.requirements.values_list('id', flat=True)
        mandatory_docs = category.requirements.filter(is_mandatory=True)
        
        try:
            submitted_req_ids = [int(i) for i in req_ids]
        except ValueError:
            return Response({"error": "Requirement IDs must be integers."}, status=status.HTTP_400_BAD_REQUEST)
        
        # B. Scope Check: Ensure all IDs belong to the selected category
        for s_id in submitted_req_ids:
            if s_id not in valid_req_ids_for_cat:
                return Response(
                    {"error": f"ID {s_id} is not a valid requirement for the '{category.name}' category."},
                    status=status.HTTP_400_BAD_REQUEST
                )

        # C. Mandatory Check: Ensure all 'Mandatory' requirements are satisfied
        for m_req in mandatory_docs:
            if m_req.id not in submitted_req_ids:
                return Response(
                    {"detail": f"Missing mandatory document: {m_req.document_name}"},
                    status=status.HTTP_422_UNPROCESSABLE_ENTITY
                )

        # 4. Data Preparation for Service Layer
        evidences_data = []
        for i in range(len(files)):
            evidences_data.append({
                'requirement': CategoryRequirement.objects.get(id=submitted_req_ids[i]),
                'file': files[i]
            })

        # 5. Hand-off to Service Layer for Atomic Creation
        try:
            campaign = CampaignLifecycleService.initiate_campaign(
                user=request.user,
                campaign_data=serializer.validated_data,
                evidences_data=evidences_data
            )
            
            return Response(
                {
                    "message": "Campaign initiated successfully and sent for review.", 
                    "id": campaign.id,
                    "ocr_status": "Processing Started"
                },
                status=status.HTTP_201_CREATED
            )
        except Exception as e:
            logger.error(f"Campaign creation error: {str(e)}")
            return Response({"error": "Failed to create campaign. Please try again later."}, status=status.HTTP_400_BAD_REQUEST)

    # --- Reviewer Actions ---

    @action(detail=True, methods=['post'], url_path='claim')
    def claim(self, request, pk=None):
        """Allows a reviewer to assign a pending campaign to themselves."""
        try:
            campaign = CampaignApprovalService.claim_campaign(pk, request.user)
            return Response({
                "message": "Campaign successfully claimed for review.",
                "status": campaign.status,
                "assigned_to": campaign.assigned_to.email
            }, status=status.HTTP_200_OK)
        except ComplianceError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        """Finalizes the review and sets the campaign to 'LIVE' status."""
        try:
            campaign = CampaignApprovalService.approve_campaign(pk, request.user)
            return Response({
                "message": "Campaign approved and is now LIVE.",
                "status": campaign.status,
                "approved_at": campaign.approved_at
            }, status=status.HTTP_200_OK)
        except (ComplianceError, PermissionDeniedError) as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, pk=None):
        """Rejects the campaign with a mandatory reason."""
        reason = request.data.get('reason')
        if not reason:
            return Response({"error": "A rejection reason must be provided."}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            campaign = CampaignApprovalService.reject_campaign(pk, request.user, reason)
            return Response({
                "message": "Campaign has been rejected.",
                "status": campaign.status,
                "rejection_reason": campaign.rejection_reason
            }, status=status.HTTP_200_OK)
        except PermissionDeniedError as e:
            return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)

    # --- Accountant Actions ---

    @action(detail=True, methods=['post'], url_path='upload-pod')
    def upload_pod(self, request, pk=None):
        """Allows accountants to upload disbursement receipts (PoD)."""
        campaign = self.get_object() 
        pod_file = request.FILES.get('file')
        
        if not pod_file:
            return Response({"error": "Proof of Delivery file is missing."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            CampaignLifecycleService.handle_pod_upload(campaign, request.user, pod_file)
            return Response({"message": "PoD uploaded successfully. NGO compliance status updated."})
        except (PermissionDeniedError, ComplianceError) as e:
            raise e
@category_viewset_schema
class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """
    SRS 3.1.2: Category & Requirements Discovery.
    Provides a public catalog of campaign sectors and their respective 
    mandatory documentation requirements.
    """
    # Optimization: prefetch_related reduces DB round-trips for nested requirements
    queryset = CampaignCategory.objects.filter(is_active=True).prefetch_related('requirements')
    serializer_class = CampaignCategorySerializer
    
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'description']
    ordering = ['name'] # Alphabetical ordering for better UX

    def get_permissions(self):
        """Publicly accessible to Guests, Donors, and Potential Campaigners."""
        return [permissions.AllowAny()]

@compliance_viewset_schema
class ComplianceViewSet(viewsets.GenericViewSet):
    """
    SRS 3.4.2.7: PoD Public Auditing & Reporting.
    The community oversight hub where users can flag suspicious Proof of Delivery (PoD).
    This ensures decentralised accountability within the EthioTrust ecosystem.
    """
    serializer_class = PodReportSerializer
    queryset = ProofOfDelivery.objects.all()

    def get_permissions(self):
        """
        Reporting requires authentication to prevent spam. 
        Checking status remains public for transparency.
        """
        if self.action == 'report_pod':
            return [permissions.IsAuthenticated()]
        return [permissions.AllowAny()]

    @action(detail=False, methods=['post'], url_path='report-pod')
    def report_pod(self, request):
        """
        Submits a community report against a specific NGO's Proof of Delivery.
        Triggers automatic investigation if the report threshold (e.g., 5) is met.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        try:
            # Save the report (automatically associates the current user in Serializer)
            report = serializer.save()
            
            # Automated Investigation Trigger
            pod = report.pod
            # Threshold: 5 unique reports trigger an investigation flag
            if pod.report_count >= 5 and not pod.is_under_investigation:
                pod.is_under_investigation = True
                pod.save(update_fields=['is_under_investigation'])
                
                logger.warning(
                    f"SECURITY ALERT: PoD {pod.id} moved to UNDER INVESTIGATION "
                    f"due to reaching report threshold ({pod.report_count})."
                )

            return Response({
                "status": "success",
                "message": "Report received. Our compliance team will investigate this evidence shortly.",
                "report_id": report.id
            }, status=status.HTTP_201_CREATED)

        except ComplianceError as e:
            raise e

    @action(detail=True, methods=['get'], url_path='investigation-status')
    def check_investigation_status(self, request, pk=None):
        """
        Public endpoint to verify if a PoD is currently under investigation.
        """
        pod = self.get_object() 
        return Response({
            "pod_id": pod.id,
            "campaign_title": pod.campaign.title,
            "is_under_investigation": pod.is_under_investigation,
            "report_count": pod.report_count,
            "current_status": "Under Investigation" if pod.is_under_investigation else "Verified/Active"
        })