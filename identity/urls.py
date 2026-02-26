from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import AuthViewSet, NGOStaffViewSet, AdminIAMViewSet, ReputationViewSet

# 1. ራውተር እንፈጥራለን
router = DefaultRouter()

# 2. ViewSet-ዎቹን እንመዘግባለን
# /api/v1/auth/... ሆኖ እንዲመጣ
router.register(r'auth', AuthViewSet, basename='auth')
router.register(r'staff', NGOStaffViewSet, basename='staff')
router.register(r'admin-iam', AdminIAMViewSet, basename='admin-iam')
router.register(r'reputation', ReputationViewSet, basename='reputation')

urlpatterns = [
    # ሁሉንም የ ViewSet endpoints በአንድ ላይ ያካትታል
    path('', include(router.urls)),
]