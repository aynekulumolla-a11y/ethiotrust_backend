"""
Core System Utilities URL Configuration.

General system endpoints such as dashboard summaries and health checks.
"""

from django.urls import path
from .views import DashboardSummaryAPIView

urlpatterns = [
    path('dashboard/summary/', DashboardSummaryAPIView.as_view(), name='dashboard-summary'),
]