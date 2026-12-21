-- RAG embedding tables using PostgreSQL + pgvector with HNSW cosine indexes.
-- Requires the pgvector extension installed in PostgreSQL.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS rag_policy_chunks (
    chunk_id         VARCHAR(120) PRIMARY KEY,
    doc_name         VARCHAR(100) NOT NULL,
    doc_title        VARCHAR(200) NOT NULL,
    section_heading  VARCHAR(200) NOT NULL,
    chunk_text       TEXT         NOT NULL,
    embedding        vector(768)  NOT NULL,
    embedding_model  VARCHAR(100) NOT NULL,
    updated_at       TIMESTAMP    NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS rag_review_embeddings (
    text_hash        CHAR(32)     PRIMARY KEY,
    review_text      TEXT         NOT NULL,
    embedding        vector(768)  NOT NULL,
    embedding_model  VARCHAR(100) NOT NULL,
    updated_at       TIMESTAMP    NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_rag_policy_doc
    ON rag_policy_chunks (doc_name);

CREATE INDEX IF NOT EXISTS idx_rag_policy_embedding_hnsw
    ON rag_policy_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_rag_review_model
    ON rag_review_embeddings (embedding_model);

CREATE INDEX IF NOT EXISTS idx_rag_review_embedding_hnsw
    ON rag_review_embeddings USING hnsw (embedding vector_cosine_ops);
