import uuid
from django.db import transaction
from django.conf import settings
from .models import Donation, SplitTransaction, PaymentLog
from .integrations.chapa import ChapaGateway
from decimal import Decimal

class PaymentService:
    @staticmethod
    def initialize_donation(user, campaign, amount, is_anonymous, email, first_name, last_name):
        """
        1. በዳታቤዝ 'PENDING' Donation ይፈጥራል
        2. Chapaን ጠርቶ Checkout URL ያመጣል
        """
        with transaction.atomic():
            # ሀ. መጀመሪያ ጊዜያዊ reference በመጠቀም መመዝገብ
            # (የ 'psycopg2' ስህተትን ለማስቀረት በ uuid ተተክቷል)
            temp_ref = f"TEMP-{uuid.uuid4().hex[:10]}"
            
            donation = Donation.objects.create(
                user=user if user.is_authenticated else None,
                campaign=campaign,
                amount=amount,
                is_anonymous=is_anonymous,
                payment_status=Donation.PaymentStatus.PENDING,
                chapa_reference=temp_ref 
            )
            
            # ለ Chapa የሚላክ ቋሚ እና ልዩ Reference
            tx_ref = f"ET-DON-ID-{donation.donation_id}"
            donation.chapa_reference = tx_ref
            donation.save()

            # ለ. Chapaን መጥራት
            chapa = ChapaGateway()
            # ማሳሰቢያ፡ localhost ላይ ከሆንክ Chapa ዌብሁክ መላክ አይችልም፣ በ Postman Mock ታደርገዋለህ
            callback_url = "https://your-api.com/api/payments/webhook/" 
            return_url = f"https://ethiotrust.org/campaigns/{campaign.id}/success"
            
            chapa_res = chapa.initialize_payment(
                amount=amount,
                currency="ETB",
                email=email,
                first_name=first_name,
                last_name=last_name,
                tx_ref=tx_ref,
                callback_url=callback_url,
                return_url=return_url
            )
            
            if chapa_res.get('status') == 'success':
                return chapa_res['data']['checkout_url']
            else:
                raise Exception(f"Chapa initialization failed: {chapa_res.get('message')}")

    @staticmethod
    def process_successful_donation(tx_ref, raw_data):
        """
        ክፍያው መሳካቱን Chapa ሲነግረን 95/5 የሚከፋፍል ሎጂክ
        """
        with transaction.atomic():
            # 1. ሎግ መመዝገብ
            PaymentLog.objects.create(
                chapa_reference=tx_ref,
                raw_payload=raw_data
            )

            # 2. Donation-ን ማግኘት
            donation = Donation.objects.select_for_update().get(chapa_reference=tx_ref)
            
            if donation.payment_status == Donation.PaymentStatus.SUCCESS:
                return donation 

            # 3. 95/5 ክፍፍል ማስላት
            total_amount = Decimal(str(donation.amount))
            platform_fee = total_amount * Decimal('0.05')
            ngo_share = total_amount - platform_fee

            # 4. SplitTransaction መመዝገብ
            SplitTransaction.objects.create(
                donation=donation,
                ngo_share_95=ngo_share,
                platform_fee_5=platform_fee,
                # ማስተካከያ፡ በ NGO ሞዴልህ ላይ ያለው ፊልድ 'bank_account_chapa' ነው
                ngo_bank_target=donation.campaign.ngo.bank_account_chapa, 
                settlement_status=SplitTransaction.SettlementStatus.PENDING
            )

            # 5. ስታተስ ማዘመን
            donation.payment_status = Donation.PaymentStatus.SUCCESS
            donation.save()

            # 6. በ Campaign ላይ 'current_raised' መጨመር
            campaign = donation.campaign
            campaign.current_raised += total_amount
            campaign.save()

            return donation