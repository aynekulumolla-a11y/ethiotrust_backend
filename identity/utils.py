import uuid
import logging
from django.core.cache import cache
from django.utils import timezone
from core import constants as C
from audit.services import AuditService


# Logger for Identity-specific events (SRS 5.1.2-A: Security Auditing)
logger = logging.getLogger('identity_audit')

def generate_idempotency_key():
    """
    Chapter 4.2.1: Prevents duplicate requests.
    Used for safe re-tries in registration and verification flows.
    """
    return str(uuid.uuid4())

def check_fayda_circuit_breaker():
    """
    Chapter 5.2.1: Monitors Fayda API health status.
    Uses C.RESILIENCE['FAIL_THRESHOLD'] to determine if the circuit should be OPEN.
    """
    failure_count = cache.get("fayda_failure_count", 0)
    if failure_count >= C.RESILIENCE['FAIL_THRESHOLD']: 
        return False  # Circuit is OPEN (Service blocked to prevent cascading failure)
    return True

def get_cached_verification_status(user_id):
    """
    Chapter 4.3-C: Retrieves user verification status from Redis cache.
    Reduces database load for high-frequency status checks.
    """
    return cache.get(f"user_verify_{user_id}")

def set_cached_verification_status(user_id, status):
    """
    Saves the user's verification status in Redis.
    Uses C.CACHE_TIMEOUTS['IDENTITY'] for centralized expiration management.
    """
    cache.set(
        f"user_verify_{user_id}", 
        status, 
        timeout=C.CACHE_TIMEOUTS['IDENTITY']
    )

def log_identity_audit(user, action, details, trace_id=None):
    """
    Acts as a bridge to log identity-related actions for security compliance.
    Synchronizes logs between file-based rotation and the Audit database.
    """
    
    t_id = trace_id or generate_idempotency_key()
    
    # Handle user identification for both Authenticated and Anonymous actors
    user_id = user.user_id if user and hasattr(user, 'user_id') else "ANONYMOUS"
    
    # 1. File-based logging for immediate infrastructure monitoring
    logger.info(f"[TRACE:{t_id}] USER:{user_id} | {action} | {details}")
    
    # 2. Database-based logging via AuditService for historical compliance reporting
    # Note: Actor is None if the user is anonymous (e.g., failed login attempt)
    AuditService.log_action(
        actor=user if (user and not user.is_anonymous) else None,
        action_type=action,
        table_name="USER_VIEW_ACTION", 
        target_id=user_id if isinstance(user_id, int) else None,
        new_val={"details": details},
        trace_id=t_id
    )