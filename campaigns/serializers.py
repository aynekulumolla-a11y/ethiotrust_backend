from rest_framework import serializers
from .models import CampaignCategory, CategoryRequirement,DocumentEvidence,Campaign,ProofOfDelivery,PodReport
from core import constants as C
from .validators import validate_file_security,validate_campaign_goal, validate_campaign_end_date,validate_file_security,validate_report_reason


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
    ተጠቃሚው የሚጭናቸውን ማስረጃዎች (Images/PDFs) የሚቀበል እና የሚያረጋግጥ
    """
    # ፋይሉን በምንቀበልበት ጊዜ በ validators.py የሰራነውን ጥብቅ ፍተሻ እንጠቀማለን
    file = serializers.FileField(validators=[validate_file_security])

    class Meta:
        model = DocumentEvidence
        fields = [
            'id', 
            'requirement', # የትኛው መስፈርት እንደሆነ (ለምሳሌ፡ ID 1 - Hospital Letter)
            'file', 
            'file_hash', 
            'file_type', 
            'uploaded_at'
        ]
        # እነዚህ ፊልዶች በሞዴሉ save() ሜተድ በራሳቸው ስለሚሞሉ ተጠቃሚው አይነካቸውም
        read_only_fields = ['file_hash', 'file_type', 'uploaded_at']

    def validate(self, attrs):
        """
        ተጨማሪ ፍተሻ፡ የተጫነው ፋይል ካቴጎሪው ከሚፈልገው መስፈርት (Requirement) ጋር መሄዱን ማረጋገጥ ይቻላል
        """
        file_obj = attrs.get('file')
        # የፋይል ቅጥያውን (Extension) ለማረጋገጥ (ለተጨማሪ ጥንቃቄ)
        ext = os.path.splitext(file_obj.name)[1][1:].lower()
        
        # እዚህ ጋር እንደ አስፈላጊነቱ ተጨማሪ ሎጂክ መጨመር ይቻላል
        return attrs
class CampaignCreateSerializer(serializers.ModelSerializer):
    """
    አዲስ ካምፔይን ለመፍጠር እና ማስረጃዎችን በአንድ ላይ ለመቀበል
    """
    # ማስረጃዎችን በዝርዝር (List) መልክ ለመቀበል
    evidences = DocumentEvidenceSerializer(many=True, write_only=True)
    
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

    def validate(self, attrs):
        """
        ሁለንተናዊ ፍተሻ (Cross-field validation)
        ለምሳሌ፡ የተላኩት ማስረጃዎች ብዛት ከካቴጎሪው መስፈርት ጋር መመሳሰሉን ማረጋገጥ
        """
        category = attrs.get('category')
        evidences_data = attrs.get('evidences', [])
        
        # የግዴታ (Mandatory) የሆኑ ሰነዶች በሙሉ መላካቸውን ማረጋገጥ
        required_docs = category.requirements.filter(is_mandatory=True)
        submitted_req_ids = [ev['requirement'].id for ev in evidences_data]
        
        for req in required_docs:
            if req.id not in submitted_req_ids:
                raise ComplianceError(
                    detail=f"የግዴታ ሰነድ ጎድሏል፦ {req.document_name}",
                    code="MISSING_MANDATORY_DOCUMENT"
                )
        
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

    def create(self, validated_data):
        """
        ማስረጃውን የጫነውን አካውንታንት (User) ከሪኩዌስት እንወስዳለን
        """
        validated_data['uploaded_by'] = self.context['request'].user
        return super().create(validated_data)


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