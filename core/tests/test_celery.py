"""Celery wiring: the app reads Django's CELERY_* settings and finds our tasks.

These don't need Redis or a worker: they only inspect the app's configuration.
"""

from django.conf import settings

from config import celery_app
from core.modules.memory.tasks import temp_celery_task


def test_celery_app_is_loaded_with_django():
    # config/__init__.py imports it, so .delay() from a view uses this app
    assert celery_app.main == "config"


def test_broker_comes_from_django_settings():
    assert celery_app.conf.broker_url == settings.CELERY_BROKER_URL


def test_messages_are_json_only():
    # never unpickle data from the queue: pickle can run arbitrary code
    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.accept_content == ["json"]


def test_memory_task_is_registered():
    celery_app.loader.import_default_modules()  # what a worker does at start (autodiscover)
    assert temp_celery_task.name in celery_app.tasks


def test_memory_task_options():
    assert temp_celery_task.acks_late is True  # ack after the task finishes, not before
    assert temp_celery_task.max_retries == 3
