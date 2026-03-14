from django.urls import path
from .views import DashboardSummaryAPIView

urlpatterns = [
    # ... ሌሎች URLዎች ...
    path('dashboard/summary/', DashboardSummaryAPIView.as_view(), name='dashboard-summary'),
]