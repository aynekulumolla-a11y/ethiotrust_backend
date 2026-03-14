import hmac
import hashlib
import json
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from .serializers import DonationInitiateSerializer
from .services import PaymentService
from .models import Donation
from .schema import donation_initiate_schema, chapa_webhook_schema

from .tasks import async_process_webhook
@donation_initiate_schema
class DonationInitiateView(APIView):
    """
    ለጋሹ ልገሳ ለመጀመር የሚጠራው Endpoint።
    የ Chapa Checkout URL ይመልሳል።
    """
    permission_classes = [permissions.AllowAny] # Guest ልገሳ ስለሚፈቀድ

    def post(self, request):
        serializer = DonationInitiateSerializer(data=request.data, context={'request': request})
        
        if serializer.is_valid():
            try:
                campaign = serializer.validated_data['campaign']
                amount = serializer.validated_data['amount']
                is_anonymous = serializer.validated_data.get('is_anonymous', False)
                
                user = request.user
                
                # 🚨 ማስተካከያ፡ CustomUser ሞዴል ላይ full_name ብቻ ነው ያለህ
                if user.is_authenticated:
                    email = user.email
                    # full_name-ን ለሁለት ከፍለን ለ Chapa እናዘጋጃለን
                    name_parts = user.full_name.split(' ', 1)
                    first_name = name_parts[0]
                    last_name = name_parts[1] if len(name_parts) > 1 else "Donor"
                else:
                    # ለእንግዳ (Guest) ለጋሾች
                    email = "guest@ethiotrust.org"
                    first_name = "Guest"
                    last_name = "Donor"

                # 2. ሰርቪሱን ጠርቶ የክፍያ ገጽ (Checkout URL) ማመንጨት
                checkout_url = PaymentService.initialize_donation(
                    user=user,
                    campaign=campaign,
                    amount=amount,
                    is_anonymous=is_anonymous,
                    email=email,
                    first_name=first_name,
                    last_name=last_name
                )

                return Response({
                    "status": "success",
                    "checkout_url": checkout_url
                }, status=status.HTTP_201_CREATED)

            except Exception as e:
                return Response({
                    "status": "error",
                    "message": str(e)
                }, status=status.HTTP_400_BAD_REQUEST)
        
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@chapa_webhook_schema
class ChapaWebhookView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        # 🚨 መፍትሄ፡ ከ DRF request ይልቅ ቀጥታ የ Django 'raw request' body-ን እናንብብ
        # ይህ 'RawPostDataException'ን ይከላከላል
        try:
            raw_body = request._request.body
        except Exception:
            # ለደህንነት ሲባል ጥሬ ቦዲውን ማግኘት ካልተቻለ ከራሱ ከ request ለመውሰድ እንሞክራለን
            raw_body = request.body

        chapa_signature = request.headers.get('x-chapa-signature')
        secret_key = settings.CHAPA_SECRET_KEY

        if not chapa_signature:
            return Response({"error": "Signature missing"}, status=status.HTTP_401_UNAUTHORIZED)

        # HMAC ማረጋገጫ
        hash_object = hmac.new(
            secret_key.encode('utf-8'), 
            msg=raw_body, 
            digestmod=hashlib.sha256
        )
        calculated_signature = hash_object.hexdigest()

        if not hmac.compare_digest(calculated_signature, chapa_signature):
            return Response({"error": "Invalid signature"}, status=status.HTTP_401_UNAUTHORIZED)

        # ዳታውን ማንበብ
        data = request.data
        tx_ref = data.get('tx_ref')
        status_from_chapa = data.get('status')

        if status_from_chapa == 'success':
            async_process_webhook.delay(tx_ref, data)
            return Response({"message": "Webhook verified"}, status=status.HTTP_200_OK)
        
        return Response({"message": "Failed"}, status=status.HTTP_400_BAD_REQUEST)