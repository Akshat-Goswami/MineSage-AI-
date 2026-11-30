from datetime import timedelta

from celery import Celery

from app.core.config import get_settings

settings = get_settings()
celery_app = Celery("minesage", broker=settings.redis_url, backend=settings.redis_url, include=["app.tasks"])
celery_app.conf.update(task_serializer="json", accept_content=["json"], result_serializer="json", task_acks_late=True, worker_prefetch_multiplier=1, task_track_started=True, broker_connection_retry_on_startup=True, beat_schedule={"recover-queued-documents": {"task": "documents.recover_queued", "schedule": timedelta(seconds=60)}})

