"""
Campaigns Module URL Configuration.

Manages routing for Crowdfunding Campaigns, Categories, 
and Compliance/Verification processes.
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CampaignViewSet, CategoryViewSet, ComplianceViewSet

router = DefaultRouter()
router.register(r'list', CampaignViewSet, basename='campaign')
router.register(r'categories', CategoryViewSet, basename='category')
router.register(r'compliance', ComplianceViewSet, basename='compliance')

urlpatterns = [
    path('', include(router.urls)),
]