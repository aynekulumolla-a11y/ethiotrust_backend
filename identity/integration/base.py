import requests
import logging
from django.conf import settings
from core import constants as C

# Dedicated logger for integration tracking (SRS 5.1.2-B)
logger = logging.getLogger('identity_integration')

class BaseIntegration:
    """
    Base class for all external API communications (SRS 5.2.3).
    Standardizes request handling, timeout management, and logging for resilience.
    """
    def __init__(self, base_url):
        self.base_url = base_url
        # Fallback to 10 seconds if RETRY_DELAY_SEC is not defined in constants
        self.timeout = getattr(C, 'RESILIENCE', {}).get('RETRY_DELAY_SEC', 10) 

    def _get_headers(self):
        """
        Generates standard request headers. 
        Can be overridden by child classes for specialized authentication (e.g., Bearer tokens).
        """
        return {
            "Content-Type": "application/json",
            "X-App-ID": "EthioTrust_V1",
            "Accept": "application/json",
        }

    def _handle_request(self, method, endpoint, data=None, params=None):
        """
        A unified wrapper for Python Requests.
        Handles execution, status code validation, and standardized error logging.
        """
        url = f"{self.base_url}{endpoint}"
        try:
            response = requests.request(
                method=method,
                url=url,
                json=data,
                params=params,
                headers=self._get_headers(),
                timeout=self.timeout
            )
            
            # Automatically raises an exception for 4xx or 5xx status codes
            response.raise_for_status()
            return response.json()
            
        except requests.exceptions.Timeout:
            logger.error(f"External Service Timeout [{url}]: Service failed to respond within {self.timeout}s.")
            return None
            
        except requests.exceptions.RequestException as e:
            # Logs the detailed error for forensic analysis (SRS 5.1.2-B)
            logger.error(f"External Service Communication Error [{url}]: {str(e)}")
            return None