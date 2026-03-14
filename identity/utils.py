import uuid
import logging
from django.core.cache import cache
from django.utils import timezone
from core import constants as C

# Logger for Identity-specific events based on SRS 5.1.2-A
logger = logging.getLogger('identity_audit')

def generate_idempotency_key():
    """
    Chapter 4.2.1: Prevents duplicate requests.
    Used for registration and verification flows.
    """
    return str(uuid.uuid4())

def check_fayda_circuit_breaker():
    """
    Chapter 5.2.1: Monitors Fayda API health using RESILIENCE constants.
    """
    # Using C.RESILIENCE['FAIL_THRESHOLD'] instead of hardcoded 5
    failure_count = cache.get("fayda_failure_count", 0)
    if failure_count >= C.RESILIENCE['FAIL_THRESHOLD']: 
        return False  # Circuit is OPEN (Service blocked)
    return True

def get_cached_verification_status(user_id):
    """
    Chapter 4.3-C: Uses CACHE_TIMEOUTS for consistency.
    Retrieves verification status from Redis.
    """
    return cache.get(f"user_verify_{user_id}")

def set_cached_verification_status(user_id, status):
    """
    Saves the user's verification status in Redis.
    Uses C.CACHE_TIMEOUTS['IDENTITY'] (1 hour) as defined in constants.
    """
    cache.set(
        f"user_verify_{user_id}", 
        status, 
        timeout=C.CACHE_TIMEOUTS['IDENTITY']
    )

# identity/utils.py

def log_identity_audit(user, action, details, trace_id=None):
    """
    ይህ ፈንክሽን እንደ ድልድይ (Bridge) በመሆን ከ Views የሚመጡ ኦዲቶችን ወደ ዳታቤዝ ይልካል።
    """
    from audit.services import AuditService
    
    t_id = trace_id or generate_idempotency_key()
    
    # ተጠቃሚው ከሌለ (None ከሆነ) ID-ውን "ANONYMOUS" እንበለው
    user_id = user.user_id if user and hasattr(user, 'user_id') else "ANONYMOUS"
    
    # 1. ወደ ፋይል መጻፍ (File log)
    logger.info(f"[TRACE:{t_id}] USER:{user_id} | {action} | {details}")
    
    # 2. ወደ ዳታቤዝ መላክ (Database log)
    # ማሳሰቢያ፡ actor=user ሲሆን user None ሊሆን ይችላል (Anonymous login attempt)
    AuditService.log_action(
        actor=user if (user and not user.is_anonymous) else None,
        action_type=action,
        table_name="USER_VIEW_ACTION", 
        target_id=user_id if isinstance(user_id, int) else None,
        new_val={"details": details},
        trace_id=t_id
    )