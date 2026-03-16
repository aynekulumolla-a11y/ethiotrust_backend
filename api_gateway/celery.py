"""
Celery configuration for EthioTrust project.

This module initializes Celery, links it with Django settings,
and enables automatic task discovery across all registered apps.
"""

import os
from celery import Celery

# 1. Set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'api_gateway.settings')

app = Celery('api_gateway')

# 2. Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
# Namespace='CELERY' means all celery-related config keys should 
# have a `CELERY_` prefix in settings.py.
app.config_from_object('django.conf:settings', namespace='CELERY')

# 3. Load task modules from all registered Django apps.
app.autodiscover_tasks()

@app.task(bind=True, ignore_result=True)
def debug_task(self):
    """
    A simple task to verify that the Celery worker is 
    correctly receiving and executing tasks.
    """
    print(f'Request: {self.request!r}')