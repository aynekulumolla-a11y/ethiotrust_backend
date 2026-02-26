from django.contrib import admin
from django.urls import path, include
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

urlpatterns = [
    # 1. Django Admin Panel
    path('admin/', admin.site.urls),

    # 2. Identity & IAM Endpoints (Version 1)
    # ይህ በ identity/urls.py የሰራናቸውን (register, me, staff, etc.) ያጠቃልላል
    path('api/v1/', include('identity.urls')),

    # 3. SimpleJWT Authentication (Login & Refresh)
    # SDD 3.5.2: Stateless JWT Authentication
    path('api/v1/auth/login/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/v1/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # ወደፊት ለሚመጡ ሞጁሎች (Placeholder)
    # path('api/v1/campaigns/', include('campaigns.urls')),
    # path('api/v1/payments/', include('payments.urls')),
]