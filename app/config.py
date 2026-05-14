from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str
    database_url: str  # set via DATABASE_URL env var — no default to avoid leaking credentials

    census_data_dir: Path = Path("./data/census")
    artifacts_dir: Path = Path("./artifacts")
    working_memory_dir: Path = Path("./working_memory")
    templates_dir: Path = Path("./artifact_templates")

    openai_model: str = "gpt-4o"
    max_tokens: int = 4096
    temperature: float = 0.1

    max_code_retries: int = 3
    code_exec_timeout: int = 30

    embedding_model: str = "text-embedding-3-small"
    embedding_dims: int = 1536

    short_term_window: int = 20
    long_term_top_k: int = 3
    rag_top_k: int = 10

    force_reindex: bool = False  # set FORCE_REINDEX=true in .env to truncate + rebuild chunks

    @field_validator("artifacts_dir", "working_memory_dir", "census_data_dir", "templates_dir", mode="after")
    @classmethod
    def resolve_path(cls, v: Path) -> Path:
        return v.resolve()

    def ensure_dirs(self) -> None:
        for d in (self.artifacts_dir, self.working_memory_dir):
            d.mkdir(parents=True, exist_ok=True)


settings = Settings()
