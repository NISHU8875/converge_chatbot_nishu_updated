from pydantic import BaseModel


class Citation(BaseModel):
    chunk_id: str
    source_file: str        # "Karnataka" | "Odisha" | "MP"
    section: str            # e.g. "Chapter 3 > Literacy Rate"
    snippet: str            # short excerpt (≤300 chars)
    relevance_score: float = 0.0
