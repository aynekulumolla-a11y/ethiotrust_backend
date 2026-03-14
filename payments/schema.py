from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes, OpenApiResponse
from .serializers import DonationInitiateSerializer
from rest_framework import serializers

# ለ Webhook ምላሽ የሚሆን ባዶ Serializer (ለ Swagger ብቻ)
class WebhookResponseSerializer(serializers.Serializer):
    message = serializers.CharField()

# 1. ለ DonationInitiateView
donation_initiate_schema = extend_schema(
    summary="የልገሳ ክፍያ መጀመሪያ (Initialize Donation)",
    request=DonationInitiateSerializer,
    responses={
        201: OpenApiResponse(
            description="በስኬት ተፈጥሯል - የ Chapa URL ተልኳል",
            response=OpenApiTypes.OBJECT,
        ),
        400: OpenApiResponse(description="የመረጃ ስህተት"),
    },
    tags=['Payments']
)

# 2. ለ ChapaWebhookView
chapa_webhook_schema = extend_schema(
    summary="የ Chapa Webhook መቀበያ",
    description="ከ Chapa የሚመጣ የክፍያ ማረጋገጫ:: (Internal Use Only)",
    parameters=[
        OpenApiParameter(
            name='x-chapa-signature',
            type=str,
            location=OpenApiParameter.HEADER,
            required=True,
            description="HMAC SHA256 Signature"
        ),
    ],
    # 🚨 እዚህ ጋር OBJECT ከማለት ይልቅ ባዶ Serializer መጠቀም 500 Errorን ይከላከላል
    responses={
        200: WebhookResponseSerializer,
        401: OpenApiResponse(description="Invalid Signature"),
    },
    tags=['Webhooks']
)