from pydantic import BaseModel

from app.schemas.artifact import Artifact
from app.schemas.citation import Citation


class ChatRequest(BaseModel):
    user_uuid: str
    session_id: str | None = None
    message: str


class ToolTraceEntry(BaseModel):
    tool_name: str
    input: dict
    output: str
    error: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    response: str
    citations: list[Citation]
    artifacts: list[Artifact]
    query_type: str
    tool_trace: list[ToolTraceEntry]


class SessionSummary(BaseModel):
    session_id: str
    title: str | None
    created_at: str
    last_active: str
    message_count: int = 0


class MessageRecord(BaseModel):
    id: str
    role: str
    content: str
    citations: list[Citation]
    artifact_paths: list[str]
    created_at: str
