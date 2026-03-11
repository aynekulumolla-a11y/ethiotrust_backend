import os
from rest_framework import serializers
from .models import CampaignCategory, CategoryRequirement,DocumentEvidence,Campaign,ProofOfDelivery,PodReport
from core import constants as C
from .validators import validate_file_security,validate_campaign_goal, validate_campaign_end_date,validate_file_security,validate_report_reason

from core.exceptions import ComplianceError
class CategoryRequirementSerializer(serializers.ModelSerializer):
    """
    ለእያንዳንዱ ካቴጎሪ የሚያስፈልጉ ሰነዶችን ዝርዝር የሚያሳይ (Read-only)
    """
    class Meta:
        model = CategoryRequirement
        fields = ['id', 'document_name', 'is_mandatory', 'ocr_template_id', 'ocr_keywords']

class CampaignCategorySerializer(serializers.ModelSerializer):
    """
    የካምፔይን ዘርፎችን ከነመስፈርቶቻቸው የሚያሳይ ዋና ሲሪያላይዘር
    """
    # 'requirements' የሚለው ስም በ Model ላይ ካለው related_name ጋር ተመሳሳይ መሆን አለበት
    requirements = CategoryRequirementSerializer(many=True, read_only=True)
    
    class Meta:
        model = CampaignCategory
        fields = [
            'id', 
            'name', 
            'description', 
            'is_active', 
            'ocr_template_id', 
            'requirements', 
            'created_at'
        ]
        read_only_fields = ['created_at']

    def validate_name(self, value):
        """
        የካቴጎሪ ስም ርዝመት ከ constants.py በላይ እንዳይሆን መከላከያ
        """
        if len(value) > C.FIELD_LIMITS['NAME']:
            raise serializers.ValidationError(
                f"የዘርፉ ስም ከ {C.FIELD_LIMITS['NAME']} ቁምፊዎች መብለጥ የለበትም።"
            )
        return value
 # ቀደም ብለን የሰራነው ቫሊደተር

class DocumentEvidenceSerializer(serializers.ModelSerializer):
    """
    ተጠቃሚው የሚጭናቸውን ማስረጃዎች የሚቀበል እና ለሪቪውየሩ የ OCR ውጤት የሚያሳይ
    """
    file = serializers.FileField(validators=[validate_file_security])
    
    # አዲስ፡ የ OCR ውጤቱን ለሪቪውየሩ ለማሳየት (Read-only)
    ocr_details = serializers.SerializerMethodField()

    class Meta:
        model = DocumentEvidence
        fields = [
            'id', 
            'requirement', 
            'file', 
            'file_hash', 
            'file_type', 
            'uploaded_at',
            'ocr_details' # አዲስ ተጨምሯል
        ]
        read_only_fields = ['file_hash', 'file_type', 'uploaded_at', 'ocr_details']

    def get_ocr_details(self, obj):
        """
        ከዚህ ፋይል ጋር የተያያዘውን የ OCR ውጤት (Score, Fraud, Keywords) ያመጣል።
        """
        # በ OCRResult ሞዴል ላይ evidence = OneToOneField(DocumentEvidence, related_name='ocr_result') ካልህ፡
        ocr = obj.ocr_results.first()
        
        if ocr:
            return {
                "confidence_score": ocr.confidence_score,
                "is_fraudulent": ocr.is_fraudulent,
                "matched_keywords": ocr.extracted_json.get('matched_keywords', []),
                # "raw_text": ocr.extracted_json.get('raw_text') # ሪቪውየሩ ሙሉ ጽሁፉን እንዲያይ ከፈለግክ
            }
        return None

    def validate(self, attrs):
        # የነበረው ቫሊደተር እንዳለ ይቀጥላል
        return attrs
class CampaignDetailSerializer(serializers.ModelSerializer):
    """
    ለሪቪውየር (Reviewer) ዝርዝር መረጃ ከነ OCR ውጤቱ እና ከነ ማስረጃው የሚያሳይ።
    """
    # ቀደም ብለን የሰራነውን DocumentEvidenceSerializer (ocr_details ያለበትን) እንጠቀማለን
    evidences = DocumentEvidenceSerializer(many=True, read_only=True)
    
    # ተጨማሪ መረጃዎችን ለንባብ እንዲያመቹ ማውጣት
    category_name = serializers.ReadOnlyField(source='category.name')
    ngo_name = serializers.ReadOnlyField(source='ngo.name')
    user_full_name = serializers.ReadOnlyField(source='user.full_name')
    
    # የሁኔታው (Status) የጽሁፍ መግለጫ (ለምሳሌ፡ 'OCR_VERIFIED' -> 'OCR የተረጋገጠ')
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = Campaign
        fields = [
            'id', 
            'title', 
            'description', 
            'status', 
            'status_display',
            'is_high_risk', # ይህ ለሪቪውየሩ 'Fraud Badge' ለማሳየት ይጠቅማል
            'goal_amount', 
            'end_date', 
            'category_name', 
            'ngo_name', 
            'user_full_name',
            'evidences', # እያንዳንዱ ማስረጃ ከነ OCR ውጤቱ እዚህ ይገባል
            'rejection_reason', # ውድቅ ተደርጎ ከሆነ ምክንያቱ እዚህ ይታያል
            'created_at'
        ]
        read_only_fields = fields # ሁሉም ለንባብ ብቻ ናቸው
class CampaignCreateSerializer(serializers.ModelSerializer):
    """
    አዲስ ካምፔይን ለመፍጠር እና ማስረጃዎችን በአንድ ላይ ለመቀበል
    """
    # ማስረጃዎችን በዝርዝር (List) መልክ ለመቀበል
    evidences = DocumentEvidenceSerializer(many=True, write_only=True, required=False)
    
    # በ validators.py የሰራናቸውን ህጎች እዚህ እንጠቀማለን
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

    # campaigns/serializers.py

    def validate(self, attrs):
        """
        የ evidences ፍተሻን ከዚህ እናስወጣዋለን ምክንያቱም ዳታው 
        በ View ውስጥ ስለሚሰበሰብ ሴሪያላዘሩ ጋር አይደርስም።
        """
        return attrs

    def create(self, validated_data):
        """
        ይህ ክፍል ካምፔይኑን እና ማስረጃዎቹን በዳታቤዝ ውስጥ ያስቀምጣል
        ማሳሰቢያ፦ ይህንን ወደ Service Layer መውሰድ ይቻላል (Recommended)
        """
        evidences_data = validated_data.pop('evidences')
        # ተጠቃሚውን ከሪኩዌስቱ ኮንቴክስት እንወስዳለን
        validated_data['user'] = self.context['request'].user
        
        campaign = Campaign.objects.create(**validated_data)
        
        # ማስረጃዎቹን መፍጠር
        for evidence in evidences_data:
            DocumentEvidence.objects.create(campaign=campaign, **evidence)
            
        return campaign

class ProofOfDeliverySerializer(serializers.ModelSerializer):
    """
    NGOው የገንዘብ ማከፋፈያ ማስረጃ (ደረሰኝ/ፎቶ) የሚጭንበት ሲሪያላይዘር
    """
    # ፋይሉን በምንቀበልበት ጊዜ የደህንነት እና የመጠን ፍተሻ እናደርጋለን
    evidence_url = serializers.FileField(validators=[validate_file_security])

    class Meta:
        model = ProofOfDelivery
        fields = [
            'id', 
            'campaign', 
            'ngo', 
            'evidence_url', 
            'submission_date', 
            'report_count', 
            'is_under_investigation', 
            'uploaded_by'
        ]
        # እነዚህ ፊልዶች በሲስተሙ የሚሞሉ ስለሆኑ ተጠቃሚው (NGO) አይነካቸውም
        read_only_fields = [
            'submission_date', 
            'report_count', 
            'is_under_investigation', 
            'uploaded_by'
        ]

    def validate_campaign(self, value):
        """
        ካምፔይኑ መጠናቀቁን (COMPLETED) ማረጋገጫ ሎጂክ እዚህ ማከል ይቻላል
        """
        if value.status != C.CAMPAIGN_STATUS['COMPLETED']:
            raise ComplianceError(
                detail="ማስረጃ (PoD) መጫን የሚቻለው ለተጠናቀቁ ካምፔይኖች ብቻ ነው።",
                code="CAMPAIGN_NOT_COMPLETED"
            )
        return value

    


class PodReportSerializer(serializers.ModelSerializer):
    """
    ተጠቃሚዎች በ NGO ማስረጃ ላይ ቅሬታ የሚያቀርቡበት ሲሪያላይዘር
    """
    # ምክንያቱ በቂ መሆኑን ለማረጋገጥ ቫሊደተሩን እንጠቀማለን
    reason = serializers.CharField(validators=[validate_report_reason])

    class Meta:
        model = PodReport
        fields = ['id', 'pod', 'user', 'reason', 'reported_at']
        # ተጠቃሚው እና ሰዓቱ በሲስተሙ ስለሚሞሉ read_only ይሆናሉ
        read_only_fields = ['user', 'reported_at']

    def validate(self, attrs):
        """
        አንድ ተጠቃሚ አንድን PoD ከአንድ ጊዜ በላይ ሪፖርት እንዳያደርግ መከላከያ
        """
        user = self.context['request'].user
        pod = attrs.get('pod')
        
        if PodReport.objects.filter(user=user, pod=pod).exists():
            raise ComplianceError(
                detail="ይህንን ማስረጃ ቀደም ብለው ሪፖርት አድርገዋል።",
                code="DUPLICATE_REPORT"
            )
        return attrs

    def create(self, validated_data):
        """
        ሪፖርቱን የላከውን ተጠቃሚ መመዝገብ እና በ ProofOfDelivery ቴብል ላይ 
        የሪፖርት ብዛቱን (report_count) በአንድ መጨመር።
        """
        validated_data['user'] = self.context['request'].user
        report = super().create(validated_data)
        
        # በ PoD ቴብል ላይ ያለውን ቆጣሪ ማሳደግ (ይህ በ Signal ቢሰራ ይመረጣል ግን ለጊዜው እዚህ ይሁን)
        pod = report.pod
        pod.report_count += 1
        pod.save()
        
        return report