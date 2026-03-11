from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter, OpenApiTypes

from .serializers import (
    CampaignCreateSerializer, CampaignDetailSerializer, 
    ProofOfDeliverySerializer, CampaignCategorySerializer, PodReportSerializer
)

campaign_viewset_schema = extend_schema_view(
    list=extend_schema(
        summary="የካምፔይኖች ዝርዝር (Feed)",
        description="እንደ ተጠቃሚው ሚና (Role) የተጣራ ዝርዝር ያሳያል። ሪቪውየሮች የራሳቸውን NGO ብቻ፣ ተራ ተጠቃሚዎች LIVE የሆኑትን ብቻ ያያሉ።",
        parameters=[
            OpenApiParameter("status", type=str, description="LIVE, PENDING, COMPLETED..."),
            OpenApiParameter("category", type=int, description="የካቴጎሪ ID"),
            OpenApiParameter("search", type=str, description="በርዕስ ወይም በመግለጫ መፈለጊያ"),
        ]
    ),
    retrieve=extend_schema(
        summary="የአንድ ካምፔይን ዝርዝር መረጃ",
        description="የካምፔይኑን ሙሉ ዳታ፣ የተጫኑ ማስረጃዎችን እና (ለሪቪውየር ከሆነ) የOCR ውጤቶችን ያሳያል።",
        responses={200: CampaignDetailSerializer}
    ),
    create=extend_schema(
        summary="አዲስ ካምፔይን መመዝገቢያ (Multipart)",
        description="""
        **ማሳሰቢያ:** ዳታው `multipart/form-data` መሆን አለበት።
        - `evidences_files`: የፋይሎች ዝርዝር
        - `evidences_requirements`: የRequirement IDs ዝርዝር
        """,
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
                    'evidences_files': {'type': 'array', 'items': {'type': 'string', 'format': 'binary'}},
                    'evidences_requirements': {'type': 'array', 'items': {'type': 'integer'}}
                },
                'required': ['category', 'ngo', 'title', 'goal_amount', 'end_date']
            }
        },
        responses={201: OpenApiTypes.OBJECT}
    ),
    claim=extend_schema(
        summary="ካምፔይን ለግምገማ መያዝ (Claim)",
        description="ሪቪውየሩ ካምፔይኑን ለራሱ ይመድባል።",
        request=None,
        responses={200: OpenApiTypes.OBJECT}
    ),
    approve=extend_schema(
        summary="ካምፔይን ማጽደቅ (Approve)",
        description="ሪቪውየሩ ካምፔይኑን ወደ 'LIVE' ይቀይረዋል።",
        request=None,
        responses={200: OpenApiTypes.OBJECT}
    ),
    reject=extend_schema(
        summary="ካምፔይን ውድቅ ማድረግ (Reject)",
        description="ሪቪውየሩ ምክንያቱን በመጥቀስ ካምፔይኑን ውድቅ ያደርጋል።",
        request={'application/json': {'type': 'object', 'properties': {'reason': {'type': 'string'}}}},
        responses={200: OpenApiTypes.OBJECT}
    ),
    upload_pod=extend_schema(
        summary="የክፍያ ማረጋገጫ መጫኛ (PoD)",
        description="አካውንታንቱ የክፍያ ማስረጃ ፋይል (Receipt) የሚጭንበት።",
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

from .serializers import CampaignCategorySerializer, PodReportSerializer

# CategoryViewSet Schema
category_viewset_schema = extend_schema_view(
    list=extend_schema(
        summary="የዘርፎች (Sectors) ዝርዝር",
        description="በሲስተሙ ያሉ ንቁ የሆኑ የካምፔይን ዘርፎችን እና ለእያንዳንዳቸው የሚያስፈልጉ ሰነዶችን (Requirements) ያሳያል።",
        parameters=[
            OpenApiParameter("search", type=str, description="በዘርፍ ስም ወይም መግለጫ መፈለጊያ"),
        ]
    ),
    retrieve=extend_schema(
        summary="የአንድ ዘርፍ ዝርዝር መረጃ",
        description="አንድን ዘርፍ በID ለይቶ ዝርዝር መረጃውን እና የግዴታ ሰነዶቹን ለማየት።"
    ),
)

# ComplianceViewSet Schema
compliance_viewset_schema = extend_schema_view(
    report_pod=extend_schema(
        summary="በማስረጃ (PoD) ላይ ቅሬታ ማቅረቢያ",
        description="""
        ተጠቃሚዎች በ NGO ማስረጃ ላይ ጥርጣሬ ካላቸው ሪፖርት ያደርጋሉ።
        - ሪፖርት ለማድረግ Log-in ማድረግ ያስፈልጋል።
        - የሪፖርት ብዛት 5 ሲሞላ ማስረጃው በራስ-ሰር 'Under Investigation' ይሆናል።
        """,
        request=PodReportSerializer,
        responses={201: OpenApiTypes.OBJECT}
    ),
    check_investigation_status=extend_schema(
        summary="የምርመራ ሁኔታ መከታተያ",
        description="አንድ ማስረጃ (PoD) በምርመራ ላይ መሆኑን እና የተጠቆመበትን ብዛት ለማየት።",
        responses={200: OpenApiTypes.OBJECT}
    ),
)