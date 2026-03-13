import uuid
from django.db import transaction
from django.conf import settings
from .models import Donation, SplitTransaction, PaymentLog
from .integrations.chapa import ChapaGateway
from decimal import Decimal

class PaymentService:
    @staticmethod
    def initialize_donation(user, campaign, amount, is_anonymous, email, first_name, last_name):
        with transaction.atomic():
            # 1. ጊዜያዊ reference በመጠቀም መመዝገብ
            temp_ref = f"TEMP-{uuid.uuid4().hex[:10]}"
            
            donation = Donation.objects.create(
                user=user if user.is_authenticated else None,
                campaign=campaign,
                amount=amount,
                is_anonymous=is_anonymous,
                payment_status=Donation.PaymentStatus.PENDING,
                chapa_reference=temp_ref 
            )
            
            # 2. ለ Chapa የሚላክ ቋሚ እና ልዩ Reference
            tx_ref = f"ET-DON-ID-{donation.donation_id}"
            donation.chapa_reference = tx_ref
            donation.save()

            # 3. የ Chapa Subaccount ID-ን ማግኘት
            # በ NGO ሞዴልህ ላይ የጨመርከው ፊልድ እዚህ ጋር ጥቅም ላይ ይውላል
            subaccount_id = campaign.ngo.chapa_subaccount_id

            # 4. Chapaን መጥራት
            chapa = ChapaGateway()
            
            # ማሳሰቢያ፡ callback_url-ን በ settings.py ብታደርገው ይመረጣል
            callback_url = "https://your-api.com/api/payments/webhook/" 
            return_url = f"https://ethiotrust.org/campaigns/{campaign.id}/success"
            
            # --- ማሻሻያ፡ subaccount_id አብሮ ይላካል ---
            chapa_res = chapa.initialize_payment(
                amount=amount,
                currency="ETB",
                email=email,
                first_name=first_name,
                last_name=last_name,
                tx_ref=tx_ref,
                callback_url=callback_url,
                return_url=return_url,
                subaccount_id=subaccount_id # Chapa 95/5 እንዲከፍል የሚያዘው ይህ ነው
            )
            
            if chapa_res.get('status') == 'success':
                return chapa_res['data']['checkout_url']
            else:
                # Chapa ስህተት ቢመልስ የተፈጠረውን donation record እናጠፋዋለን (ወይም ሎግ እናደርጋለን)
                raise Exception(f"Chapa initialization failed: {chapa_res.get('message')}")

    @staticmethod
    def process_successful_donation(tx_ref, raw_data):
        """
        ክፍያው መሳካቱን Chapa ሲነግረን በሲስተማችን የሂሳብ መዝገብ የምናስተካክልበት።
        Chapa ቀጥታ ስለከፈለው እዚህ ጋር 'SETTLED' ብለን እንመዘግባለን።
        """
        with transaction.atomic():
            # 1. ለደህንነት እና ለኦዲት ሎግ መመዝገብ
            PaymentLog.objects.create(
                chapa_reference=tx_ref,
                raw_payload=raw_data
            )

            # 2. የልገሳ መረጃውን ከዳታቤዝ ማግኘት
            donation = Donation.objects.select_for_update().get(chapa_reference=tx_ref)
            
            # ክፍያው ቀደም ብሎ ከተመዘገበ በድጋሚ እንዳይሰራ መከላከል
            if donation.payment_status == Donation.PaymentStatus.SUCCESS:
                return donation 

            # 3. የ 95/5 ክፍፍልን ለሪፖርት ማስላት
            total_amount = Decimal(str(donation.amount))
            platform_fee = total_amount * Decimal('0.05')
            ngo_share = total_amount - platform_fee

            # 4. SplitTransaction መመዝገብ
            # ማሳሰቢያ፡ Chapa በስተጀርባ ክፍፍሉን ስለፈጸመው ሁኔታውን 'SETTLED' እናደርጋለን
            SplitTransaction.objects.create(
                donation=donation,
                ngo_share_95=ngo_share,
                platform_fee_5=platform_fee,
                ngo_bank_target=donation.campaign.ngo.bank_account_chapa,
                settlement_status=SplitTransaction.SettlementStatus.SETTLED 
            )

            # 5. የልገሳውን ሁኔታ ወደ 'SUCCESS' መቀየር
            donation.payment_status = Donation.PaymentStatus.SUCCESS
            donation.save()

            # 6. በ Campaign ላይ 'current_balance' ማዘመን
            campaign = donation.campaign
            campaign.current_balance += total_amount
            campaign.save()

            return donation