from pydantic import BaseModel

class Summary(BaseModel):
    summary: str
    action_items: list[str]
    decisions: list[str]

class TextIn(BaseModel):
    title: str = "Untitled meeting"
    transcript: str