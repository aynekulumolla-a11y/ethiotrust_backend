"""
Main URL Configuration for EthioTrust Backend.
Routes all incoming requests to specialized modules.
"""

from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView
from rest_framework_simplejwt.views import TokenRefreshView
from drf_spectacular.views import (
    SpectacularAPIView, 
    SpectacularRedocView, 
    SpectacularSwaggerView
)

# Versioning prefix for clarity and future-proofing
API_V1_PREFIX = 'api/v1/'

urlpatterns = [
    # ROOT REDIRECT: Fixes 404 by sending users directly to documentation
    path('', RedirectView.as_view(url='/docs/', permanent=False)),

    # ADMIN PANEL
    path('admin/', admin.site.urls),
    
    # BUSINESS MODULES
    path(API_V1_PREFIX, include([
        path('identity/', include('identity.urls')),
        path('campaigns/', include('campaigns.urls')),
        path('payments/', include('payments.urls')),
        path('audit/', include('audit.urls')),
        path('core/', include('core.urls')),
    ])),

    # SECURITY & AUTHENTICATION
    path(f'{API_V1_PREFIX}token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # API DOCUMENTATION (OpenAPI 3.0)
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]