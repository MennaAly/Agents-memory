# Load the Celery app when Django starts, so task.delay() uses our broker settings.
from .celery import app as celery_app

__all__ = ("celery_app",)
