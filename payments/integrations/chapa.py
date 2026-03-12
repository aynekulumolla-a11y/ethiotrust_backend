import requests
from django.conf import settings
from .base import PaymentGateway

class ChapaGateway(PaymentGateway):
    def __init__(self):
        # ቁልፎቹን ከ settings እንወስዳለን
        self.secret_key = settings.CHAPA_SECRET_KEY
        self.public_key = settings.CHAPA_PUBLIC_KEY 
        self.base_url = "https://api.chapa.co/v1"
        self.headers = {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json"
        }

    def initialize_payment(self, amount, currency, email, first_name, last_name, tx_ref, callback_url):
        """
        ይህ ሜተድ ለጋሹን ወደ Chapa Checkout ገጽ የሚወስድ URL ያመነጫል።
        """
        url = f"{self.base_url}/transaction/initialize"
        payload = {
            "amount": str(amount),
            "currency": currency,
            "email": email,
            "first_name": first_name,
            "last_name": last_name,
            "tx_ref": tx_ref,
            "callback_url": callback_url,
            # ለ 95/5 Split logic Chapa ላይ አስቀድመህ sub-accounts ከፈጠርክ እዚህ ጋር መጨመር ይቻላል
            "customization": {
                "title": "EthioTrust Donation",
                "description": f"Campaign Donation - Ref: {tx_ref}"
            }
        }
        
        try:
            response = requests.post(url, json=payload, headers=self.headers)
            response.raise_for_status() # ስህተት ካለ Exception እንዲፈጥር
            return response.json()
        except requests.exceptions.RequestException as e:
            # እዚህ ጋር ስህተቱን ሎግ ማድረግ ይቻላል
            return {"status": "failed", "message": str(e)}