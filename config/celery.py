"""Celery app: runs background tasks in a separate worker process.

Start a worker with:  uv run celery -A config worker -l info
Django puts task messages on Redis (the broker); the worker takes them and runs them.
"""

import os

from celery import Celery

# the worker is its own process, so it must load Django settings itself
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

app = Celery("config")

# read every Django setting that starts with CELERY_ (e.g. CELERY_BROKER_URL)
app.config_from_object("django.conf:settings", namespace="CELERY")

# find tasks.py in every installed app
app.autodiscover_tasks()
