import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data/meetings")
DATA.mkdir(parents=True, exist_ok=True)

def save(meeting: dict):
    (DATA / f"{meeting['id']}.json").write_text(json.dumps(meeting, indent=2))

def create(title: str) -> dict:
    meeting = {
        "id": uuid.uuid4().hex[:8],
        "title": title,
        "status": "processing",   # processing | done | failed
        "created_at": datetime.now(timezone.utc).isoformat(),
        "transcript": None,
        "summary": None,
        "error": None,
    }
    save(meeting)
    return meeting

def get(meeting_id: str) -> dict | None:
    path = DATA / f"{meeting_id}.json"
    return json.loads(path.read_text()) if path.exists() else None

def list_all() -> list[dict]:
    items = [json.loads(p.read_text()) for p in DATA.glob("*.json")]
    return sorted(items, key=lambda m: m["created_at"], reverse=True)