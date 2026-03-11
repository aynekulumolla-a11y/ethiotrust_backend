from django.db import models
from django.conf import settings
from campaigns.models import Campaign
from core import constants as C 

class Donation(models.Model):
    """ DONATION Table - Section 3.4.2.13 """
    class PaymentStatus(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        SUCCESS = 'SUCCESS', 'Success'
        FAILED = 'FAILED', 'Failed'

    donation_id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, blank=True, 
        related_name='donations'
    )
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name='donations')
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    
    chapa_reference = models.CharField(max_length=C.FIELD_LIMITS['ID_NUMBER'], unique=True)
    payment_status = models.CharField(
        max_length=20, 
        choices=PaymentStatus.choices, 
        default=PaymentStatus.PENDING
    )
    
    is_anonymous = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'DONATION'
        indexes = [
            models.Index(fields=['chapa_reference'], name=C.DB_INDEXES['TX_CHAPA_REF']),
            models.Index(fields=['payment_status']),
        ]

    def __str__(self):
        return f"Donation {self.donation_id}: {self.amount} {C.SYSTEM_DEFAULTS['CURRENCY']}"

# --- እዚህ ጋር አዲስ ክላስ መጀመር አለበት ---
class SplitTransaction(models.Model):
    """ SPLIT_TRANSACTION Table - Section 3.4.2.14 """
    class SettlementStatus(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        PROCESSED = 'PROCESSED', 'Processed'
        SETTLED = 'SETTLED', 'Settled'
        HELD = 'HELD', 'Held'

    split_id = models.BigAutoField(primary_key=True)
    donation = models.OneToOneField(
        Donation, 
        on_delete=models.CASCADE, 
        related_name='split_details'
    )
    ngo_share_95 = models.DecimalField(max_digits=15, decimal_places=2)
    platform_fee_5 = models.DecimalField(max_digits=15, decimal_places=2)
    
    ngo_bank_target = models.CharField(max_length=C.FIELD_LIMITS['ID_NUMBER'])
    settlement_status = models.CharField(
        max_length=20, 
        choices=SettlementStatus.choices, 
        default=SettlementStatus.PENDING
    )
    settlement_date = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'SPLIT_TRANSACTION'

class PaymentLog(models.Model):
    """ የ Chapa Webhook ጥሬ መረጃ መመዝገቢያ (ለደህንነት) """
    log_id = models.BigAutoField(primary_key=True)
    chapa_reference = models.CharField(max_length=100, db_index=True)
    raw_payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'PAYMENT_LOG'