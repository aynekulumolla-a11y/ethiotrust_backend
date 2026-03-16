"""
Payments Module URL Configuration.

Handles financial transactions, including:
- Donation initiation via Chapa
- Asynchronous Webhook processing for payment verification
"""

ffrom django.urls import path
from .views import DonationInitiateView, ChapaWebhookView

urlpatterns = [
    path('donate/', DonationInitiateView.as_view(), name='donate-initiate'),
    path('webhook/', ChapaWebhookView.as_view(), name='chapa-webhook'),
]