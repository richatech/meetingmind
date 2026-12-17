from dotenv import load_dotenv

load_dotenv()  # must run before db.py reads DATABASE_URL

import shutil
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from .db import Base, SessionLocal, engine, get_db
from .models import ActionItem, Decision, Meeting
from .schemas import ActionItemPatch, TextIn
from .summarize import summarize
from .transcribe import transcribe

from .tasks import summarize_task, transcribe_task

app = FastAPI(title="MeetingMind")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(engine)  # creates the tables if they don't exist yet

with SessionLocal() as db:
    db.execute(
        update(Meeting)
        .where(Meeting.status == "processing")
        .values(status="failed", error="Interrupted by a server restart")
    )
    db.commit()

UPLOADS = Path("data/uploads")
UPLOADS.mkdir(parents=True, exist_ok=True)


def to_dict(m: Meeting) -> dict:
    """Same JSON shape the frontend already expects."""
    return {
        "id": m.id,
        "title": m.title,
        "status": m.status,
        "created_at": m.created_at.isoformat(),
        "transcript": m.transcript,
        "error": m.error,
        "summary": None if m.summary is None else {
            "summary": m.summary,
            "action_items": [
                {"id": a.id, "task": a.task, "owner": a.owner, "due": a.due, "done": a.done}
                for a in m.action_items
            ],
            "decisions": [d.text for d in m.decisions],
        },
    }


def process(meeting_id: str, audio_path: str | None = None, transcript: str | None = None):
    """Slow work, runs in the background. Sessions are opened only when needed,
    so no database connection is held open while Whisper or the LLM is running."""
    try:
        text = transcribe(audio_path) if audio_path else transcript
        with SessionLocal() as db:
            db.get(Meeting, meeting_id).transcript = text
            db.commit()

        result = summarize(text)

        with SessionLocal() as db:
            m = db.get(Meeting, meeting_id)
            m.summary = result.summary
            m.action_items = [ActionItem(**a.model_dump()) for a in result.action_items]
            m.decisions = [Decision(text=t) for t in result.decisions]
            m.status = "done"
            db.commit()
    except Exception as e:
        with SessionLocal() as db:
            m = db.get(Meeting, meeting_id)
            m.status = "failed"
            m.error = str(e)
            db.commit()


def create_meeting(db: Session, title: str) -> Meeting:
    meeting = Meeting(title=title)
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    return meeting

def create_meeting(db: Session, title: str, transcript: str | None = None) -> Meeting:
    meeting = Meeting(title=title, transcript=transcript)
    if transcript:
        meeting.status = "transcribed"
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    return meeting


def enqueue(db: Session, meeting: Meeting, task, *args):
    """Queue a job; if the queue is down, say so instead of leaving the meeting stuck."""
    try:
        task.delay(*args)
    except Exception:
        meeting.status = "failed"
        meeting.error = "Job queue unavailable"
        db.commit()
        raise HTTPException(status_code=503, detail="Job queue unavailable, try again shortly")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/meetings", status_code=202)
def upload_audio(
    file: UploadFile = File(...),
    title: str = Form("Untitled meeting"),
    db: Session = Depends(get_db),
):
    meeting = create_meeting(db, title)
    path = UPLOADS / f"{meeting.id}_{Path(file.filename).name}"
    with path.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    enqueue(db, meeting, transcribe_task, meeting.id, str(path.resolve()))
    return to_dict(meeting)


@app.post("/meetings/text", status_code=202)
def upload_text(body: TextIn, db: Session = Depends(get_db)):
    meeting = create_meeting(db, body.title, transcript=body.transcript)
    enqueue(db, meeting, summarize_task, meeting.id)
    return to_dict(meeting)


@app.get("/meetings")
def list_meetings(db: Session = Depends(get_db)):
    stmt = (
        select(Meeting)
        .options(selectinload(Meeting.action_items), selectinload(Meeting.decisions))
        .order_by(Meeting.created_at.desc())
    )
    return [to_dict(m) for m in db.scalars(stmt)]


@app.get("/meetings/{meeting_id}")
def get_meeting(meeting_id: str, db: Session = Depends(get_db)):
    meeting = db.get(Meeting, meeting_id)
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return to_dict(meeting)


@app.patch("/action-items/{item_id}")
def update_action_item(item_id: int, body: ActionItemPatch, db: Session = Depends(get_db)):
    item = db.get(ActionItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Action item not found")
    item.done = body.done
    db.commit()
    return {"id": item.id, "done": item.done}

@app.post("/meetings/{meeting_id}/retry", status_code=202)
def retry_meeting(meeting_id: str, db: Session = Depends(get_db)):
    meeting = db.get(Meeting, meeting_id)
    if not meeting or not meeting.transcript:
        raise HTTPException(status_code=404, detail="Meeting or transcript not found")
    meeting.status = "transcribed"
    meeting.error = None
    db.commit()
    enqueue(db, meeting, summarize_task, meeting.id)
    return to_dict(meeting)