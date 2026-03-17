from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import Donation, SplitTransaction, PaymentLog

class SplitTransactionInline(admin.StackedInline):
    
    model = SplitTransaction
    extra = 0
    readonly_fields = [
        'ngo_share_95', 'platform_fee_5', 'ngo_bank_target', 
        'settlement_status', 'created_at'
    ]
    can_delete = False

@admin.register(Donation)
class DonationAdmin(admin.ModelAdmin):
   
    list_display = [
        'donation_id', 'user', 'campaign', 'amount', 
        'payment_status', 'chapa_reference', 'created_at'
    ]
    list_filter = ['payment_status', 'is_anonymous', 'created_at']
    search_fields = ['chapa_reference', 'user__full_name', 'campaign__title']
    readonly_fields = ['donation_id', 'created_at', 'chapa_reference']
    inlines = [SplitTransactionInline]
    
   
    ordering = ['-created_at']

@admin.register(SplitTransaction)
class SplitTransactionAdmin(admin.ModelAdmin):
   
    list_display = [
        'split_id', 'donation', 'ngo_share_95', 
        'platform_fee_5', 'settlement_status', 'created_at'
    ]
    list_filter = ['settlement_status', 'created_at']
    search_fields = ['donation__chapa_reference', 'ngo_bank_target']
    readonly_fields = ['created_at']

@admin.register(PaymentLog)
class PaymentLogAdmin(admin.ModelAdmin):
    
    list_display = ['log_id', 'chapa_reference', 'created_at']
    readonly_fields = ['log_id', 'chapa_reference', 'raw_payload', 'created_at']
    search_fields = ['chapa_reference']

   
    def has_add_permission(self, request):
        return False