"""
Core Middlewares for EthioTrust System.

Standardizes incoming request data before it reaches the views.
"""

import json
import logging

logger = logging.getLogger(__name__)

class LowercaseEmailMiddleware:
    """
    Ensures that all 'email' fields in the request body (JSON) 
    or POST data are converted to lowercase to maintain data consistency.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # 1. Handle JSON data (primarily for DRF APIs)
        if request.content_type == 'application/json' and request.body:
            try:
                data = json.loads(request.body)
                if isinstance(data, dict) and 'email' in data:
                    data['email'] = data['email'].lower()
                    # Re-encoding the body for subsequent middleware/views
                    request._body = json.dumps(data).encode('utf-8')
            except (json.JSONDecodeError, AttributeError) as e:
                logger.debug(f"Middleware skipped JSON email lowering: {e}")

        # 2. Handle standard Form data (POST)
        if request.method == 'POST' and 'email' in request.POST:
            try:
                request.POST._mutable = True
                request.POST['email'] = request.POST['email'].lower()
                request.POST._mutable = False
            except AttributeError:
                pass
            
        return self.get_response(request)