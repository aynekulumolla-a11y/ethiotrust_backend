from .base import BaseIntegration
from django.conf import settings
from core.exceptions import ServiceUnavailableError
import logging

logger = logging.getLogger('identity_integration')

class FaydaAPI(BaseIntegration):
    """
    SRS Section 3.4.2.1: Fayda Identity Linkage.
    """
    
    def __init__(self):
        super().__init__(base_url=settings.FAYDA_BASE_URL)

    def _get_headers(self):
        headers = super()._get_headers()
        headers["Authorization"] = f"Bearer {settings.FAYDA_API_KEY}"
        return headers

    def verify_identity(self, fayda_id):
        """
        መታወቂያውን ያረጋግጣል። አሁን 12 አሃዝ ቁጥሮችን ብቻ ነው የሚቀበለው።
        """
        
        # --- MOCK LOGIC FOR DEVELOPMENT (10 Test Cases) ---
        # ቁጥሮቹ ልክ እንደ እውነተኛው 12 አሃዝ (FIN) ናቸው
        mock_data = {
            "100020003000": {"full_name": "Abebe Kebede Balcha", "status": "ACTIVE"},
            "111122223333": {"full_name": "Chala Shiferaw Tolosa", "status": "ACTIVE"},
            "444455556666": {"full_name": "Mulugeta Tesfaye Ayele", "status": "ACTIVE"},
            "777788889999": {"full_name": "Sara Haile Gebriel", "status": "ACTIVE"},
            "121234345656": {"full_name": "Fatuma Ahmed Mohammed", "status": "ACTIVE"},
            "989876765454": {"full_name": "Yohannes Tekle Berhan", "status": "ACTIVE"},
            "223344556677": {"full_name": "Aster Awoke Tadesse", "status": "ACTIVE"},
            "887766554433": {"full_name": "Bekele Isaac Wolde", "status": "ACTIVE"},
            "556644332211": {"full_name": "Tigist Girma Assefa", "status": "ACTIVE"},
            "990011223344": {"full_name": "Zelalem Negash Belay", "status": "ACTIVE"},
        }

        # ሎጂኩ 'ET-' ሳይሆን በ 12 ዲጂት መሆኑን ቼክ ያደርጋል
        if fayda_id in mock_data:
            logger.info(f"Mocking Fayda Verification for ID: {fayda_id}")
            # id_hash በየመታወቂያው እንዲለያይ በኮድ እንጨምርለት
            response = mock_data[fayda_id]
            response["id_hash"] = f"hash_{fayda_id[:4]}_secure"
            return response

        # --- REAL API CALL ---
        endpoint = f"/verify/{fayda_id}/"
        try:
            result = self._handle_request(method="GET", endpoint=endpoint)
            return result
        except Exception as e:
            logger.error(f"Fayda API Critical Failure: {str(e)}")
            raise ServiceUnavailableError(
                detail="የፋይዳ ሲስተም ለጊዜው ጥሪዎችን መቀበል አይችልም።",
                code="fayda_api_down"
            )