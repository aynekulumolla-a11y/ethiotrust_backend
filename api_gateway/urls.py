from django.contrib import admin
from django.urls import path, include
from rest_framework_simplejwt.views import TokenRefreshView
from drf_spectacular.views import (
    SpectacularAPIView, 
    SpectacularRedocView, 
    SpectacularSwaggerView
)

urlpatterns = [
    path('admin/', admin.site.urls),
    
    # Modules
    path('api/v1/', include('identity.urls')),
    path('api/v1/', include('campaigns.urls')),
    path('api/payments/', include('payments.urls')),
    path('api/audit/', include('audit.urls')),
    path('api/core/', include('core.urls')),

    # Token management
    path('api/v1/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # Schema & Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]