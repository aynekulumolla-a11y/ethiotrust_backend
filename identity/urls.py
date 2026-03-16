"""
Identity Module URL Configuration.

Handles routing for Authentication, Identity Access Management (IAM),
NGO Staff management, and User Reputation tracking.
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import AuthViewSet, NGOStaffViewSet, AdminIAMViewSet, ReputationViewSet

router = DefaultRouter()
router.register(r'auth', AuthViewSet, basename='auth')
router.register(r'admin-iam', AdminIAMViewSet, basename='admin-iam')
router.register(r'staff', NGOStaffViewSet, basename='staff')
router.register(r'reputation', ReputationViewSet, basename='reputation')

urlpatterns = [
    path('', include(router.urls)),
]