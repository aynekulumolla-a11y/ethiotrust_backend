import requests
from django.conf import settings
from .base import PaymentGateway

class ChapaGateway(PaymentGateway):
    def __init__(self):
        self.secret_key = settings.CHAPA_SECRET_KEY
        self.public_key = settings.CHAPA_PUBLIC_KEY 
        self.base_url = "https://api.chapa.co/v1"
        self.headers = {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json"
        }

    def initialize_payment(self, amount, currency, email, first_name, last_name, tx_ref, callback_url, return_url, subaccount_id=None):
        """
        አሁን subaccount_id ከተላከ Chapa 95/5 ክፍፍሉን በራሱ ይሰራል።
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
            "return_url": return_url,
            "customization": {
                "title": "EthioTrust", 
                "description": f"Donation {tx_ref}"
            }
        }

        # --- አዲሱ Split ሎጂክ ---
        if subaccount_id:
            payload.update({
                "subaccount_id": subaccount_id,
                "split_value": 0.05, # 5% ለፕላትፎርሙ (አንተ ጋ) ይቀራል
                "split_type": "percentage"
            })
        
        try:
            response = requests.post(url, json=payload, headers=self.headers)
            return response.json()
        except requests.exceptions.RequestException as e:
            return {"status": "failed", "message": str(e)}

    def verify_payment(self, tx_ref):
        url = f"{self.base_url}/transaction/verify/{tx_ref}"
        try:
            response = requests.get(url, headers=self.headers)
            return response.json()
        except requests.exceptions.RequestException as e:
            return {"status": "failed", "message": str(e)}