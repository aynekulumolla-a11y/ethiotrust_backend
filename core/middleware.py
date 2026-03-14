import json

class LowercaseEmailMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # JSON data (DRF) ለማስተካከል
        if request.content_type == 'application/json':
            try:
                data = json.loads(request.body)
                if 'email' in data:
                    data['email'] = data['email'].lower()
                    request._body = json.dumps(data).encode('utf-8')
            except:
                pass
        
        # Form data ለማስተካከል (ከፈለግከው)
        if hasattr(request, 'POST') and 'email' in request.POST:
            request.POST._mutable = True
            request.POST['email'] = request.POST['email'].lower()
            request.POST._mutable = False
            
        return self.get_response(request)