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
    ለጋሹ ክፍያ እንደፈጸመ የደስታ መግለጫ እና የደረሰኝ ኢሜል ይልካል።
    """
    try:
        donation = Donation.objects.select_related('user', 'campaign').get(donation_id=donation_id)
        
        # ስሙን ማዘጋጀት (ከ user ካለ አልያም Guest)
        donor_name = donation.user.full_name if donation.user else "መልካም አድራጊ"
        email_address = donation.user.email if donation.user else donation.payment_log.raw_payload.get('customer', {}).get('email')

        if not email_address:
             return f"Skipped: No email address found for donation {donation_id}"

        subject = "የልገሳ ደረሰኝ - EthioTrust"
        message = (
            f"ሰላም {donor_name}፣\n\n"
            f"ለካምፔይን '{donation.campaign.title}' ያደረጉት የ {donation.amount} ETB ልገሳ በስኬት ተጠናቋል።\n"
            f"የእርሶ ድጋፍ ለብዙዎች ተስፋ ይሆናል። እናመሰግናለን!\n\n"
            f"EthioTrust - ግልጽነት ለበጎ አድራጎት!"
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
        # ኢሜል መላኩ ቢከሽፍ ደጋግሞ እንዲሞክር እናደርጋለን
        raise self.retry(exc=exc)

@shared_task(name="payments.tasks.async_process_webhook")
def async_process_webhook(tx_ref, raw_data):
    """
    ከ Chapa የመጣውን Webhook በስተጀርባ (background) ፕሮሰስ ያደርጋል።
    ይህ ሰርቨራችን ለ Chapa ፈጣን ምላሽ (200 OK) እንዲሰጥ ይረዳል።
    """
    from .services import PaymentService
    try:
        donation = PaymentService.process_successful_donation(tx_ref, raw_data)
        
        # ክፍያው ከተመዘገበ በኋላ ደረሰኝ እንዲላክ ሌላ ታስክ እንጠራለን
        send_donation_receipt.delay(donation.donation_id)
        
        return f"SUCCESS: Webhook processed for TX: {tx_ref}"
    except Exception as e:
        return f"ERROR: Webhook processing failed: {str(e)}"