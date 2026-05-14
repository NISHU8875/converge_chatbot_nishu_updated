CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- RAG: census document chunks
CREATE TABLE IF NOT EXISTS document_chunks (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_file VARCHAR(255) NOT NULL,
    section     VARCHAR(500),
    chunk_text  TEXT NOT NULL,
    chunk_index INT,
    embedding   vector(384),
    metadata    JSONB DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding ON document_chunks
    USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- User identity
CREATE TABLE IF NOT EXISTS users (
    id          UUID PRIMARY KEY,
    display_id  VARCHAR(255) NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- Sessions (scoped to user)
CREATE TABLE IF NOT EXISTS sessions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    last_active TIMESTAMPTZ DEFAULT NOW(),
    title       VARCHAR(500),
    metadata    JSONB DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id);

-- Messages (short-term memory per session)
CREATE TABLE IF NOT EXISTS messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role            VARCHAR(50) NOT NULL,
    content         TEXT NOT NULL,
    citations       JSONB DEFAULT '[]',
    artifact_paths  JSONB DEFAULT '[]',
    tool_calls      JSONB DEFAULT '[]',
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages (session_id, created_at);

-- Long-term memory (cross-session, per user)
CREATE TABLE IF NOT EXISTS long_term_memory (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    fact_text       TEXT NOT NULL,
    fact_type       VARCHAR(100),
    embedding       vector(384),
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    relevance_score FLOAT DEFAULT 1.0
);
CREATE INDEX IF NOT EXISTS idx_ltm_embedding ON long_term_memory
    USING ivfflat (embedding vector_cosine_ops) WITH (lists = 50);
CREATE INDEX IF NOT EXISTS idx_ltm_user ON long_term_memory (user_id);
