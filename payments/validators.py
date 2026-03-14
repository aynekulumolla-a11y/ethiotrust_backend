from rest_framework import serializers
from core import constants as C

def validate_donation_amount(amount):
    """
    ዝቅተኛውን የልገሳ መጠን ብቻ ይፈትሻል።
    የ 5,000 ብር ገደብ ተነስቷል።
    """
    # 1. ዝቅተኛ የልገሳ መጠን መፈተሽ (Min = 5 ETB)
    if amount < C.LIMITS['MIN_DONATION_ETB']:
        raise serializers.ValidationError(
            f"Minimum donation amount is {C.LIMITS['MIN_DONATION_ETB']} ETB."
        )
    
    return amount