import os
from celery import Celery

# Django settings ን ለ celery ንገረው
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'api_gateway.settings')

app = Celery('api_gateway')

# 'CELERY' የሚል ቅጥያ ያላቸውን settings በሙሉ ከ settings.py አንብብ
app.config_from_object('django.conf:settings', namespace='CELERY')

# በየ app-ኡ ውስጥ ያሉ tasks.py ፋይሎችን ፈልግ
app.autodiscover_tasks()