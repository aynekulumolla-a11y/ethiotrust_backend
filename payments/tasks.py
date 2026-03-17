from celery import shared_task
from django.core.mail import send_mail
from django.conf import settings
from .models import Donation
from decimal import Decimal

@shared_task(
    name="payments.tasks.send_donation_receipt",
    bind=True,
    max_retries=3,
    default_retry_delay=60 # 1 ደቂቃ ቢቆይ
)
def send_donation_receipt(self, donation_id):
    """
    Sends a confirmation email receipt to the donor.
    """
    try:
        donation = Donation.objects.select_related('user', 'campaign').get(donation_id=donation_id)
        
        # English translations for donor identity and email retrieval
        donor_name = donation.user.full_name if donation.user else "Anonymous Donor"
        email_address = donation.user.email if donation.user else donation.payment_log.raw_payload.get('customer', {}).get('email')

        if not email_address:
             return f"Skipped: No email address found for donation {donation_id}"

        subject = "Donation Receipt - EthioTrust"
        message = (
            f"Hello {donor_name},\n\n"
            f"Your donation of {donation.amount} ETB for the campaign '{donation.campaign.title}' has been successfully completed.\n"
            f"Your support brings hope to many. Thank you for your generosity!\n\n"
            f"EthioTrust - Transparency for Philanthropy!"
        )

        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [email_address],
            fail_silently=False,
        )
        return f"SUCCESS: Receipt sent to {email_address}"

    except Exception as exc:
        
        raise self.retry(exc=exc)

@shared_task(name="payments.tasks.async_process_webhook")
def async_process_webhook(tx_ref, raw_data):
    
    from .services import PaymentService
    try:
        donation = PaymentService.process_successful_donation(tx_ref, raw_data)
        
        
        send_donation_receipt.delay(donation.donation_id)
        
        return f"SUCCESS: Webhook processed for TX: {tx_ref}"
    except Exception as e:
        return f"ERROR: Webhook processing failed: {str(e)}"