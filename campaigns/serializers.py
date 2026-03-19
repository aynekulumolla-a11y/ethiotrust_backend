import os
from rest_framework import serializers
from core.exceptions import ComplianceError
from .models import (
    CampaignCategory, CategoryRequirement, DocumentEvidence, 
    Campaign, ProofOfDelivery, PodReport
    
)
from drf_spectacular.utils import extend_schema_field
from core import constants as C
from .validators import (
    validate_file_security, validate_campaign_goal, 
    validate_campaign_end_date, validate_report_reason
)

class CategoryRequirementSerializer(serializers.ModelSerializer):
    """
    Read-only view for specific document requirements per category.
    Includes OCR metadata for automated verification triggers.
    """
    class Meta:
        model = CategoryRequirement
        fields = ['id', 'document_name', 'is_mandatory', 'ocr_template_id', 'ocr_keywords']

class CampaignCategorySerializer(serializers.ModelSerializer):
    """
    Main serializer for Campaign Categories.
    Nests requirements to inform users of mandatory documents before submission.
    """
    requirements = CategoryRequirementSerializer(many=True, read_only=True)
    
    class Meta:
        model = CampaignCategory
        fields = [
            'id', 'name', 'description', 'is_active', 
            'ocr_template_id', 'requirements', 'created_at'
        ]
        read_only_fields = ['created_at']

    def validate_name(self, value):
        """Ensures the category name adheres to global field limits."""
        if len(value) > C.FIELD_LIMITS['NAME']:
            raise serializers.ValidationError(
                f"Category name must not exceed {C.FIELD_LIMITS['NAME']} characters."
            )
        return value

class DocumentEvidenceSerializer(serializers.ModelSerializer):
    """
    Handles evidence uploads and provides nested OCR analysis results for auditors.
    """
    file = serializers.FileField(validators=[validate_file_security])
    ocr_details = serializers.SerializerMethodField()
    

    class Meta:
        model = DocumentEvidence
        fields = [
            'id', 'requirement', 'file', 'file_hash', 
            'file_type', 'uploaded_at', 'ocr_details'
        ]
        read_only_fields = ['file_hash', 'file_type', 'uploaded_at', 'ocr_details']

    @extend_schema_field(serializers.JSONField)
    def get_ocr_details(self, obj):
        """
        Retrieves consolidated OCR data (Confidence Score, Fraud Flags) 
        associated with this document instance.
        """
        ocr = obj.ocr_results.first() # Using related_name from OCRResult model
        
        if ocr:
            return {
                "confidence_score": ocr.confidence_score,
                "is_fraudulent": ocr.is_fraudulent,
                "has_stamp": ocr.has_hospital_stamp,
                "matched_keywords": ocr.extracted_json.get('matched_keywords', []),
            }
        return None

class CampaignDetailSerializer(serializers.ModelSerializer):
    """
    Comprehensive view for auditing and detail display.
    Includes deep-nesting of evidence and their respective OCR status.
    """
    evidences = DocumentEvidenceSerializer(many=True, read_only=True)
    category_name = serializers.ReadOnlyField(source='category.name')
    ngo_name = serializers.ReadOnlyField(source='ngo.ngo_name')
    user_full_name = serializers.ReadOnlyField(source='user.full_name')
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = Campaign
        fields = [
            'id', 'title', 'description', 'status', 'status_display',
            'is_high_risk', 'goal_amount', 'end_date', 'category_name', 
            'ngo_name', 'user_full_name', 'evidences', 
            'rejection_reason', 'created_at'
        ]
        read_only_fields = fields # All detailed view fields are read-only
        
class CampaignCreateSerializer(serializers.ModelSerializer):
    """
    Handles the registration of new campaigns along with multiple evidence files.
    Ensures financial and temporal constraints are met before database entry.
    """
    # Accepts evidence as a list of objects in a single request
    evidences = DocumentEvidenceSerializer(many=True, write_only=True, required=False)
    
    goal_amount = serializers.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        validators=[validate_campaign_goal]
    )
    end_date = serializers.DateTimeField(validators=[validate_campaign_end_date])

    class Meta:
        model = Campaign
        fields = [
            'id', 'category', 'ngo', 'title', 'description', 
            'goal_amount', 'end_date', 'evidences'
        ]

    def create(self, validated_data):
        """
        Creates a Campaign instance and its associated Evidence records.
        Note: Moving this logic to services.py is recommended for complex workflows.
        """
        evidences_data = validated_data.pop('evidences', [])
        validated_data['user'] = self.context['request'].user
        
        campaign = Campaign.objects.create(**validated_data)
        
        # Batch create evidence objects
        for evidence in evidences_data:
            DocumentEvidence.objects.create(campaign=campaign, **evidence)
            
        return campaign

class ProofOfDeliverySerializer(serializers.ModelSerializer):
    """
    Used by NGOs to upload official receipts/proof after fund disbursement.
    Implements strict status checks to ensure PoDs are only linked to completed campaigns.
    """
    evidence_url = serializers.FileField(validators=[validate_file_security])

    class Meta:
        model = ProofOfDelivery
        fields = [
            'id', 'campaign', 'ngo', 'evidence_url', 'submission_date', 
            'report_count', 'is_under_investigation', 'uploaded_by'
        ]
        read_only_fields = [
            'submission_date', 'report_count', 'is_under_investigation', 'uploaded_by'
        ]

    def validate_campaign(self, value):
        """Verification logic: Only 'COMPLETED' campaigns can accept Proof of Delivery."""
        if value.status != C.CAMPAIGN_STATUS['COMPLETED']:
            raise ComplianceError(
                detail="Proof of Delivery can only be uploaded for COMPLETED campaigns.",
                code="CAMPAIGN_NOT_COMPLETED"
            )
        return value

class PodReportSerializer(serializers.ModelSerializer):
    """
    Enables community flagging of suspicious Proofs of Delivery.
    Includes deduplication and automatic counter-incrementing logic.
    """
    reason = serializers.CharField(validators=[validate_report_reason])

    class Meta:
        model = PodReport
        fields = ['id', 'pod', 'user', 'reason', 'reported_at']
        read_only_fields = ['user', 'reported_at']

    def validate(self, attrs):
        """Prevents duplicate reporting by the same user on the same PoD."""
        user = self.context['request'].user
        pod = attrs.get('pod')
        
        if PodReport.objects.filter(user=user, pod=pod).exists():
            raise ComplianceError(
                detail="You have already flagged this Proof of Delivery.",
                code="DUPLICATE_REPORT"
            )
        return attrs

    def create(self, validated_data):
        """
        Registers the report and updates the PoD report counter.
        Ideally, the counter increment should be handled via a Post-Save Signal.
        """
        validated_data['user'] = self.context['request'].user
        report = super().create(validated_data)
        
        # Increment the flag counter on the associated PoD record
        pod = report.pod
        pod.report_count += 1
        pod.save()
        
        return report