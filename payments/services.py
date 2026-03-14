import uuid
from django.db import transaction
from django.conf import settings
from .models import Donation, SplitTransaction, PaymentLog
from .integrations.chapa import ChapaGateway
from decimal import Decimal

class PaymentService:
    @staticmethod
    @staticmethod
    def initialize_donation(user, campaign, amount, is_anonymous, email, first_name, last_name):
        with transaction.atomic():
            # 1. ጊዜያዊ reference በመጠቀም መመዝገብ
            temp_ref = f"TEMP-{uuid.uuid4().hex[:10]}"
            
            donation = Donation.objects.create(
                user=user if (user and user.is_authenticated) else None,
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
            subaccount_id = campaign.ngo.chapa_subaccount_id

            # 4. Chapaን መጥራት
            chapa = ChapaGateway()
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
                return_url=return_url,
                subaccount_id=subaccount_id
            )
            
            if chapa_res.get('status') == 'success':
                # --- ኦዲቱን እዚህ ጋር ነው የምንጨምረው ---
                # Chapa በስኬት Initialize ማድረጉ ሲረጋገጥ ብቻ ነው ሎግ የምናደርገው
                from audit.services import AuditService
                
                transaction.on_commit(lambda: AuditService.log_action(
                    actor=user if (user and user.is_authenticated) else None,
                    action_type="PAYMENT_INITIATED",
                    table_name="DONATION",
                    target_id=donation.donation_id,
                    new_val={
                        "amount": str(amount), 
                        "campaign": campaign.title, 
                        "tx_ref": tx_ref
                    }
                ))
                # ----------------------------------------
                
                return chapa_res['data']['checkout_url']
            else:
                # Chapa ካልተሳካ በከፊል የተፈጠረው ዳታቤዝ በ transaction.atomic ምክንያት Rollback ይደረጋል
                raise Exception(f"Chapa initialization failed: {chapa_res.get('message')}")
    @staticmethod
    def process_successful_donation(tx_ref, raw_data):
        with transaction.atomic():
            # 1. Webhook Payload Log (Raw Data)
            PaymentLog.objects.create(
                chapa_reference=tx_ref,
                raw_payload=raw_data
            )

            # 2. Get Donation record
            try:
                donation = Donation.objects.select_for_update().select_related('campaign', 'user', 'campaign__ngo').get(chapa_reference=tx_ref)
            except Donation.DoesNotExist:
                return None
            
            if donation.payment_status == Donation.PaymentStatus.SUCCESS:
                return donation 

            # 3. Calculation
            total_amount = Decimal(str(donation.amount))
            platform_fee = total_amount * Decimal('0.05')
            ngo_share = total_amount - platform_fee

            # 4. Save Split Transaction
            split_record = SplitTransaction.objects.create(
                donation=donation,
                ngo_share_95=ngo_share,
                platform_fee_5=platform_fee,
                ngo_bank_target=donation.campaign.ngo.bank_account_chapa,
                settlement_status=SplitTransaction.SettlementStatus.SETTLED 
            )

            # 5. Update Statuses
            donation.payment_status = Donation.PaymentStatus.SUCCESS
            donation.save()

            campaign = donation.campaign
            campaign.current_balance += total_amount
            campaign.save()

            # --- AUDIT, RISK & TIMELINE INTEGRATION ---
            from audit.services import AuditService
            
            donor_display = "Anonymous" if donation.is_anonymous else (donation.user.full_name if donation.user else "መልካም አድራጊ")

            transaction.on_commit(lambda: (
                # ሀ. የውስጥ ክፍያ ኦዲት
                AuditService.log_action(
                    actor=donation.user,
                    action_type="PAYMENT_SUCCESS",
                    table_name="DONATION",
                    target_id=donation.donation_id,
                    new_val={"amount": str(total_amount), "tx_ref": tx_ref}
                ),
                
                # ለ. የክፍፍል (Split) ኦዲት - ፋይናንስ ምርመራ ከመጣ
                AuditService.log_action(
                    actor=None, # System Action
                    action_type="SPLIT_RECORDED",
                    table_name="SPLIT_TRANSACTION",
                    target_id=split_record.split_id,
                    new_val={
                        "ngo_share": str(ngo_share),
                        "fee": str(platform_fee),
                        "status": "SETTLED"
                    }
                ),

                # ሐ. ከፍተኛ ልገሳ ከሆነ Risk Alert መፍጠር
                AuditService.create_risk_alert(
                    campaign=campaign,
                    alert_type="LARGE_DONATION",
                    risk_level="LOW",
                    description=f"ከፍተኛ ልገሳ ({total_amount} ETB) በ{donor_display} ተመዝግቧል።"
                ) if total_amount > 50000 else None,

                # መ. ለህዝብ ግልጽነት (Transparency Timeline)
                AuditService.add_to_timeline(
                    campaign=campaign,
                    event_type="DONATION_RECEIVED",
                    description=f"አዲስ ልገሳ {total_amount} ETB በ{donor_display} ተደረገ።"
                )
            ))

            return donation