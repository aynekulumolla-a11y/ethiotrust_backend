"""
Global Constants for the EthioTrust Backend.

This module contains all business logic limits, roles, status codes, 
and system-wide configurations to ensure consistency across modules.
"""
# =============================================================================
# 1. FINANCIAL & BUSINESS LOGIC
# =============================================================================
FEES = {
    'PLATFORM_PERCENTAGE': 5.0,     # 5% platform maintenance fee
    'NGO_SHARE_PERCENTAGE': 95.0    # 95% net disbursement to NGO
}

LIMITS = {
    'MIN_DONATION_ETB': 5.0,
    'L1_MAX_DONATION_ETB': 5000.0,  # Max donation without Fayda ID verification
}


COMPLIANCE = {
    'POD_DUE_DAYS': 30,             # Days allowed to upload Proof of Disbursement
}

# =============================================================================
# 2. IDENTITY & ACCESS MANAGEMENT (IAM)
# =============================================================================
ROLES = {
    'INDIVIDUAL': 'INDIVIDUAL',
    'NGO_ADMIN': 'NGO_ADMIN',
    'REVIEWER': 'REVIEWER',
    'ACCOUNTANT': 'ACCOUNTANT',
    'SUPER_ADMIN': 'SUPER_ADMIN'
}

AUTH_PROVIDERS = {
    'LOCAL': 'local',
    'GOOGLE': 'google',
    'FACEBOOK': 'facebook'
}

TRUST_LEVELS = {
    'BASIC': 1,      # Level 1: Phone/Email verified
    'VERIFIED': 2    # Level 2: Fayda (National ID) verified
}

# ==========================================
# 3. SYSTEM MODULES & ARCHITECTURE (Chapter 3)
# ==========================================
MODULES = {
    'IDENTITY': 'identity',   # IAM: Fayda verification, Roles, Banning
    'CAMPAIGN': 'campaigns',  # Lifecycle, PoD Lock checks
    'PAYMENT': 'payments',    # 95/5 Split, Chapa Webhooks, Ledger
    'AUDIT': 'audit',        # Notifications, Transparency Timeline, Audit Logs
    'CORE': 'core',          # Shared Models, Constants, Base Classes
}

# Database Field Length Constraints
FIELD_LIMITS = {
    'NAME': 255,
    'PHONE': 15,
    'EMAIL': 100,
    'ID_NUMBER': 100,
    'ADDRESS': 500
}

# Media & Storage settings
STORAGE = {
    'MAX_SIZE_MB': 10,
    'ALLOWED_EXTENSIONS': ['pdf', 'jpg', 'jpeg', 'png'],
    'POD_DIR': 'compliance/pods/',      # Proof of Disbursement storage
    'NGO_DIR': 'identity/ngo_docs/',    # NGO registration documents
    'EVIDENCE_DIR': 'campaigns/evidence/' # Campaign supporting evidence
}

# Localization
SYSTEM_DEFAULTS = {
    'CURRENCY': 'ETB',
    'TIMEZONE': 'Africa/Addis_Ababa',
    'COUNTRY_CODE': 'ET'
}

# ==========================================
# 4. PERFORMANCE & RELIABILITY (Chapter 4)
# ==========================================
CACHE_TIMEOUTS = {
    'STATS': 900,      # Global statistics (15 mins)
    'TRENDING': 600,   # Trending feed (10 mins)
    'IDENTITY': 3600   # Fayda verification session (1 hour)
}

RESILIENCE = {
    'FAIL_THRESHOLD': 5,        # Circuit breaker trips after 5 failures
    'RETRY_DELAY_SEC': 300,     # Wait 5 mins before retry
    'MAX_TASK_RETRIES': 3
}

# Database Indexes (Used for documentation/custom migrations)
DB_INDEXES = {
    'FAYDA_LOOKUP': 'idx_user_fayda',
    'NGO_COMPLIANCE': 'idx_ngo_lock',
    'CAMPAIGN_FEED': 'idx_campaign_status'
}

# ==========================================
# 5. SECURITY & COMPLIANCE (Chapter 5)
# ==========================================
AUTH_CONFIG = {
    'ACCESS_TOKEN_EXPIRE_MIN': 15,
    'REFRESH_TOKEN_EXPIRE_DAYS': 7,
    'OTP_EXPIRY_SEC': 300,
    'MFA_ENABLED': True
}

AUDIT_EVENTS = {
    'FINANCIAL': 'FINANCIAL_TRANSACTION',
    'IDENTITY': 'IDENTITY_VERIFICATION',
    'SECURITY': 'SECURITY_ALERT',
    'COMPLIANCE': 'COMPLIANCE_LOG'
}

ERROR_CODES = {
    'UNAUTHORIZED': 'AUTH_401',
    'FORBIDDEN_LOCKED': 'NGO_LOCKED_403',
    'FAYDA_FAILED': 'FAYDA_SERVICE_503',
    'VALIDATION_ERROR': 'VAL_400'
}

# ==========================================
# 6. CAMPAIGN LIFECYCLE (Chapter 3)
# ==========================================
CAMPAIGN_STATUS = {
    'PENDING': 'PENDING',
    'OCR_VERIFIED': 'OCR_VERIFIED',
    'PENDING_MANUAL': 'PENDING_MANUAL', 
    'LIVE': 'LIVE',
    'REJECTED': 'REJECTED',             
    'COMPLETED': 'COMPLETED',
    'LOCKED': 'LOCKED'
}

# ==========================================
# 7. OCR & VETTING CONFIG (Chapter 3)
# ==========================================
OCR_CONFIG = {
    'MIN_CONFIDENCE': 0.60,         
    'STAMP_REQUIRED': True,         
    'MAX_RETRIES': 3,               
    'INITIAL_BACKOFF_SEC': 30       
}

# ==========================================
# 8. PAYMENT & TRANSACTION SAFETY (Chapter 3 & 5)
# ==========================================
TRANSACTION_CONFIG = {
    'IDEMPOTENCY_HEADER': 'X-Idempotency-Key', 
    'USE_ATOMIC_TRANSACTIONS': True,           
    'GATEWAY_CHAPA': 'CHAPA'
}

# ==========================================
# 9. PERFORMANCE & INDEX NAMES (Chapter 4)
# ==========================================
DB_INDEXES.update({
    'TX_CHAPA_REF': 'idx_tx_chapa_ref',
    'POD_DEADLINE': 'idx_pod_deadline',
    'CAMPAIGN_SEARCH': 'idx_search_title'  
})

# ==========================================
# 10. SECURITY & PROTOCOLS (Chapter 5)
# ==========================================
SECURITY_PROTOCOLS = {
    'ENCRYPTION_ALGO': 'AES-256',
    'TRANSIT_SEC': 'TLS_1.3',
    'MFA_REQUIRED_ROLES': ['NGO_ADMIN', 'SUPER_ADMIN']
}