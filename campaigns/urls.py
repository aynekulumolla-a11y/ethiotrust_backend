from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CampaignViewSet, CategoryViewSet, ComplianceViewSet

# Router መፍጠር
router = DefaultRouter()
router.register(r'campaigns', CampaignViewSet, basename='campaign')
router.register(r'categories', CategoryViewSet, basename='category')
router.register(r'compliance', ComplianceViewSet, basename='compliance')

urlpatterns = [
    # ሁሉንም የ ViewSet endpoints እዚህ ጋር ያካትታል
    path('', include(router.urls)),
]