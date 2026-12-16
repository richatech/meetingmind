from dotenv import load_dotenv

load_dotenv()  # must run before summarize.py reads the environment

import shutil
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from . import store
from .schemas import TextIn
from .summarize import summarize
from .transcribe import transcribe

app = FastAPI(title="MeetingMind")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173","http://localhost:5174","http://localhost:5175"],  # Vite dev server
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOADS = Path("data/uploads")
UPLOADS.mkdir(parents=True, exist_ok=True)


def process(meeting_id: str, audio_path: str | None = None, transcript: str | None = None):
    """Slow work, runs in the background after the HTTP response is sent."""
    meeting = store.get(meeting_id)
    try:
        meeting["transcript"] = transcribe(audio_path) if audio_path else transcript
        store.save(meeting)  # transcript becomes visible before the summary is ready
        meeting["summary"] = summarize(meeting["transcript"]).model_dump()
        meeting["status"] = "done"
    except Exception as e:
        meeting["status"] = "failed"
        meeting["error"] = str(e)
    store.save(meeting)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/meetings", status_code=202)
def upload_audio(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form("Untitled meeting"),
):
    meeting = store.create(title)
    path = UPLOADS / f"{meeting['id']}_{Path(file.filename).name}"
    with path.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    background.add_task(process, meeting["id"], audio_path=str(path))
    return meeting


@app.post("/meetings/text", status_code=202)
def upload_text(body: TextIn, background: BackgroundTasks):
    meeting = store.create(body.title)
    background.add_task(process, meeting["id"], transcript=body.transcript)
    return meeting


@app.get("/meetings")
def list_meetings():
    return store.list_all()


@app.get("/meetings/{meeting_id}")
def get_meeting(meeting_id: str):
    meeting = store.get(meeting_id)
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return meeting