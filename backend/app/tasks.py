import logging

from .celery_app import celery
from .db import SessionLocal
from .models import ActionItem, Decision, Meeting
from .summarize import summarize
from .transcribe import transcribe

logger = logging.getLogger(__name__)


def _fail(meeting_id: str, message: str):
    with SessionLocal() as db:
        meeting = db.get(Meeting, meeting_id)
        meeting.status = "failed"
        meeting.error = message
        db.commit()


@celery.task(name="app.tasks.transcribe_task")
def transcribe_task(meeting_id: str, audio_path: str):
    try:
        text = transcribe(audio_path)
        with SessionLocal() as db:
            meeting = db.get(Meeting, meeting_id)
            meeting.transcript = text
            meeting.status = "transcribed"
            db.commit()
    except Exception as e:
        logger.exception("transcription failed for %s", meeting_id)
        _fail(meeting_id, f"Transcription failed: {e}")
        return
    summarize_task.delay(meeting_id)       # hand over to the summary queue


@celery.task(name="app.tasks.summarize_task")
def summarize_task(meeting_id: str):
    try:
        with SessionLocal() as db:
            transcript = db.get(Meeting, meeting_id).transcript
        result = summarize(transcript)
        with SessionLocal() as db:
            meeting = db.get(Meeting, meeting_id)
            meeting.summary = result.summary
            meeting.action_items = [ActionItem(**a.model_dump()) for a in result.action_items]
            meeting.decisions = [Decision(text=t) for t in result.decisions]
            meeting.status = "done"
            meeting.error = None
            db.commit()
    except Exception as e:
        logger.exception("summary failed for %s", meeting_id)
        _fail(meeting_id, f"Summary failed: {e}")