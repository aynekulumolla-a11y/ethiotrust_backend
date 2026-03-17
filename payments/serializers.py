from rest_framework import serializers
from .models import Donation
from core import constants as C

from .validators import validate_donation_amount

class DonationInitiateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Donation
        fields = ['campaign', 'amount', 'is_anonymous']

    def validate_amount(self, value):
 
        return validate_donation_amount(value)
class DonationReadSerializer(serializers.ModelSerializer):
   
    campaign_title = serializers.CharField(source='campaign.title', read_only=True)
    donor_name = serializers.SerializerMethodField()

    class Meta:
        model = Donation
        fields = [
            'donation_id', 'campaign_title', 'amount', 
            'payment_status', 'is_anonymous', 'donor_name', 'created_at'
        ]

    def get_donor_name(self, obj):
       
        if obj.is_anonymous:
            return "Anonymous Donor"
        return obj.user.full_name if obj.user else "Guest Donor"