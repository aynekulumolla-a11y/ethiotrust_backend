from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter, OpenApiTypes
from .serializers import (
    CampaignDetailSerializer, 
    PodReportSerializer
)

# --- Campaign ViewSet Schema ---
campaign_viewset_schema = extend_schema_view(
    list=extend_schema(
        summary="List Campaigns (Feed)",
        description="Returns a filtered list of campaigns based on user role. "
                    "Reviewers see their NGO's campaigns; public users see only LIVE campaigns.",
        parameters=[
            OpenApiParameter("status", type=str, description="Filter by status (LIVE, PENDING, etc.)"),
            OpenApiParameter("category", type=int, description="Filter by Category ID"),
            OpenApiParameter("search", type=str, description="Search by title or description"),
        ]
    ),
    retrieve=extend_schema(
        summary="Campaign Detailed View",
        description="Provides full campaign data, uploaded evidence, and OCR results (accessible to reviewers).",
        responses={200: CampaignDetailSerializer}
    ),
    create=extend_schema(
        summary="Register New Campaign (Multipart)",
        description="Submit a new campaign request with supporting documents. "
                    "Must be sent as `multipart/form-data`.",
        request={
            'multipart/form-data': {
                'type': 'object',
                'properties': {
                    'category': {'type': 'integer'},
                    'ngo': {'type': 'integer'},
                    'title': {'type': 'string'},
                    'description': {'type': 'string'},
                    'goal_amount': {'type': 'number'},
                    'end_date': {'type': 'string', 'format': 'date-time'},
                    'evidences_files': {
                        'type': 'array', 
                        'items': {'type': 'string', 'format': 'binary'},
                        'description': 'List of evidence files (PDF/Images)'
                    },
                    'evidences_requirements': {
                        'type': 'array', 
                        'items': {'type': 'integer'},
                        'description': 'Matching Requirement IDs for each file'
                    }
                },
                'required': ['category', 'ngo', 'title', 'goal_amount', 'end_date']
            }
        },
        responses={201: OpenApiTypes.OBJECT}
    ),
    claim=extend_schema(
        summary="Claim Campaign for Review",
        description="Allows a staff member to assign a campaign to themselves for auditing.",
        request=None,
        responses={200: OpenApiTypes.OBJECT}
    ),
    approve=extend_schema(
        summary="Approve Campaign",
        description="Changes campaign status to 'LIVE' after successful audit.",
        request=None,
        responses={200: OpenApiTypes.OBJECT}
    ),
    reject=extend_schema(
        summary="Reject Campaign",
        description="Declines the campaign request with a mandatory reason for the user.",
        request={'application/json': {'type': 'object', 'properties': {'reason': {'type': 'string'}}}},
        responses={200: OpenApiTypes.OBJECT}
    ),
    upload_pod=extend_schema(
        summary="Upload Proof of Delivery (PoD)",
        description="Used by NGO accountants to upload public proof of fund disbursement.",
        request={
            'multipart/form-data': {
                'type': 'object',
                'properties': {
                    'file': {'type': 'string', 'format': 'binary'}
                }
            }
        },
        responses={200: OpenApiTypes.OBJECT}
    ),
)

# --- Category ViewSet Schema ---
category_viewset_schema = extend_schema_view(
    list=extend_schema(
        summary="List Campaign Categories",
        description="Returns all active sectors and their document requirements.",
        parameters=[
            OpenApiParameter("search", type=str, description="Search by category name"),
        ]
    ),
    retrieve=extend_schema(
        summary="Get Category Details",
        description="Detailed information about a specific sector and its mandatory documents."
    ),
)

# --- Compliance ViewSet Schema ---
compliance_viewset_schema = extend_schema_view(
    report_pod=extend_schema(
        summary="Report Suspicious PoD",
        description="Allows authenticated users to flag suspicious Proofs of Delivery. "
                    "Reaching the threshold triggers an automatic investigation status.",
        request=PodReportSerializer,
        responses={201: OpenApiTypes.OBJECT}
    ),
    check_investigation_status=extend_schema(
        summary="Check Investigation Status",
        description="View how many flags a PoD has received and its current investigation status.",
        responses={200: OpenApiTypes.OBJECT}
    ),
)