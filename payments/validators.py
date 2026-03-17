from rest_framework import serializers
from core import constants as C

def validate_donation_amount(amount):
    
    
    if amount < C.LIMITS['MIN_DONATION_ETB']:
        raise serializers.ValidationError(
            f"Minimum donation amount is {C.LIMITS['MIN_DONATION_ETB']} ETB."
        )
    
    return amount