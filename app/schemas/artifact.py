from pydantic import BaseModel


class Artifact(BaseModel):
    artifact_type: str      # "chart" | "table" | "summary"
    filename: str           # basename under artifacts/{session_id}/
    description: str
    session_id: str
