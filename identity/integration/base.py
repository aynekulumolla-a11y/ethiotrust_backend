import requests
import logging
from django.conf import settings
from core import constants as C

logger = logging.getLogger('identity_integration')

class BaseIntegration:
    """
    Base class for all external API communications (SRS 5.2.3).
    """
    def __init__(self, base_url):
        self.base_url = base_url
        # በ constants ውስጥ የተቀመጠውን ሰከንድ ይጠቀማል
        self.timeout = getattr(C, 'RESILIENCE', {}).get('RETRY_DELAY_SEC', 10) 

    def _get_headers(self):
        """መሰረታዊ ሄደሮች (በልዩ APIዎች ሊቀየሩ ይችላሉ)"""
        return {
            "Content-Type": "application/json",
            "X-App-ID": "EthioTrust_V1",
        }

    def _handle_request(self, method, endpoint, data=None, params=None):
        url = f"{self.base_url}{endpoint}"
        try:
            response = requests.request(
                method=method,
                url=url,
                json=data,
                params=params,
                headers=self._get_headers(), # ሄደሩን እዚህ ጋር ይጠራዋል
                timeout=self.timeout
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            # SRS 5.1.2-B: ስህተቱን በሎግ መመዝገብ
            logger.error(f"External Service Error [{url}]: {str(e)}")
            return None