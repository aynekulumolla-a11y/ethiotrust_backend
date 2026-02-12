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

def log_identity_audit(user, action, details, trace_id=None):
    """
    Section 3.6.1 & 5.1.2-A: Records Identity-specific events with Trace ID.
    Identifies if the action is a FINANCIAL, IDENTITY, or SECURITY event 
    using C.AUDIT_EVENTS.
    """
    timestamp = timezone.now().isoformat()
    t_id = trace_id or generate_idempotency_key()
    
    # Using C.AUDIT_EVENTS['IDENTITY'] for default categorization
    event_category = C.AUDIT_EVENTS['IDENTITY']
    
    log_entry = (
        f"[{timestamp}] [TRACE:{t_id}] [CAT:{event_category}] "
        f"USER_ID: {user.user_id} | ACTION: {action} | DETAILS: {details}"
    )
    
    logger.info(log_entry)