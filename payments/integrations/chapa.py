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

    def initialize_payment(self, amount, currency, email, first_name, last_name, tx_ref, callback_url, return_url):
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
            "return_url": return_url,
            "customization": {
                # Title-ን ወደ 16 ፊደል አሳጥረናል (ለምሳሌ: EthioTrust)
                "title": "EthioTrust", 
                # Description ላይ ኮሎን (:) አውጥተናል
                "description": f"Donation for Campaign {tx_ref}"
            }
        }
        
        try:
            response = requests.post(url, json=payload, headers=self.headers)
            # የ Chapa API ስህተት ቢመልስ እንኳ የ JSON መረጃውን ማየት እንድንችል raise_for_status()ን በጥንቃቄ እንይዛለን
            res_data = response.json()
            return res_data
        except requests.exceptions.RequestException as e:
            return {"status": "failed", "message": str(e)}

    def verify_payment(self, tx_ref):
        """
        ክፍያው በ Chapa በኩል በትክክል መፈጸሙን ቼክ ማድረጊያ (ግዴታ መኖር አለበት)።
        """
        url = f"{self.base_url}/transaction/verify/{tx_ref}"
        try:
            response = requests.get(url, headers=self.headers)
            return response.json()
        except requests.exceptions.RequestException as e:
            return {"status": "failed", "message": str(e)}