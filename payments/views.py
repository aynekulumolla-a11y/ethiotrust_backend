from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from .serializers import DonationInitiateSerializer
from .services import PaymentService
from .models import Donation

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

class ChapaWebhookView(APIView):
    """
    Chapa ክፍያ ሲጠናቀቅ በስተጀርባ (Server-to-Server) መረጃ የሚልክበት።
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        # 1. ከ Chapa የመጣውን መረጃ መቀበል
        data = request.data
        tx_ref = data.get('tx_ref')
        status_from_chapa = data.get('status')

        if status_from_chapa == 'success':
            try:
                # 2. የ 95/5 ክፍፍልን እና የባላንስ ማስተካከያውን በሰርቪሱ መፈጸም
                PaymentService.process_successful_donation(tx_ref, data)
                return Response({"message": "Webhook processed successfully"}, status=status.HTTP_200_OK)
            except Exception as e:
                # እዚህ ጋር ስህተቱን ለኦዲት ሎግ ማድረግ አስፈላጊ ነው
                return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
        return Response({"message": "Payment not successful"}, status=status.HTTP_400_BAD_REQUEST)