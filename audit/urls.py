"""
Audit and Monitoring Module URL Configuration.

Routes for tracking system logs, risk alerts, and transparency timelines.
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import AuditLogViewSet, RiskAlertViewSet, TimelineViewSet

router = DefaultRouter()
router.register(r'logs', AuditLogViewSet, basename='audit-logs')
router.register(r'alerts', RiskAlertViewSet, basename='risk-alerts')
router.register(r'timeline', TimelineViewSet, basename='timeline')

urlpatterns = [
    path('', include(router.urls)),
]