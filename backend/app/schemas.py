from pydantic import BaseModel


class ActionItemOut(BaseModel):
    task: str
    owner: str | None = None
    due: str | None = None


class Summary(BaseModel):
    summary: str
    action_items: list[ActionItemOut]
    decisions: list[str]


class TextIn(BaseModel):
    title: str = "Untitled meeting"
    transcript: str


class ActionItemPatch(BaseModel):
    done: bool