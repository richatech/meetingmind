from dotenv import load_dotenv

load_dotenv()  # for running workers outside Docker; harmless inside it

import os

from celery import Celery

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

celery = Celery("meetingmind", broker=REDIS_URL, include=["app.tasks"])
celery.conf.update(
    task_acks_late=True,              # a task is acknowledged only after it finishes
    worker_prefetch_multiplier=1,     # a worker takes one job at a time
    broker_connection_retry_on_startup=True,
    task_routes={
        "app.tasks.transcribe_task": {"queue": "transcription"},
        "app.tasks.summarize_task": {"queue": "summary"},
    },
)