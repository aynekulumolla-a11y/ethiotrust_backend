from django.urls import path
from .views import DonationInitiateView, ChapaWebhookView

urlpatterns = [
    # ልገሳ ለመጀመር (e.g., POST /api/payments/donate/)
    path('donate/', DonationInitiateView.as_view(), name='donate-initiate'),
    
    # Chapa መረጃ የሚልክበት (e.g., POST /api/payments/webhook/)
    path('webhook/', ChapaWebhookView.as_view(), name='chapa-webhook'),
]