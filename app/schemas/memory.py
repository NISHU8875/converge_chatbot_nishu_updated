from pydantic import BaseModel


class MemoryFact(BaseModel):
    fact_text: str
    fact_type: str          # preference | insight | query_pattern | domain_fact
    user_id: str
    score: float = 0.0
