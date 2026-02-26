from django.contrib import admin
from django.urls import path, include
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

urlpatterns = [
    path('admin/', admin.site.urls),

    # 1. መጀመሪያ አጠቃላይ የኢንቲቲ ዩአርኤሎችን አስቀምጥ
    # ይህ identity.urls ውስጥ ያሉትን (auth/login, auth/register ወዘተ) ይይዛል
    path('api/v1/', include('identity.urls')),

    # 2. Refresh Tokenን ከ identity.urls ውጭ ካደረግከው ስሙን ቀይረው (ግጭት እንዳይፈጠር)
    # ወይም ደግሞ identity.urls ውስጥ ካለ እዚህ አያስፈልግህም
    path('api/v1/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
]