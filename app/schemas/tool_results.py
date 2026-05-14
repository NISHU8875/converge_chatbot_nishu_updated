from pydantic import BaseModel

from app.schemas.citation import Citation


class ChunkResult(BaseModel):
    chunk_id: str
    source_file: str
    section: str
    chunk_text: str
    score: float

    def to_citation(self, snippet_len: int = 300) -> Citation:
        snippet = self.chunk_text[:snippet_len].strip()
        if len(self.chunk_text) > snippet_len:
            snippet += "…"
        return Citation(
            chunk_id=self.chunk_id,
            source_file=self.source_file,
            section=self.section,
            snippet=snippet,
            relevance_score=self.score,
        )


class CodeResult(BaseModel):
    success: bool
    stdout: str
    stderr: str
    artifact_files: list[str]   # filenames written to artifacts/
    code: str
