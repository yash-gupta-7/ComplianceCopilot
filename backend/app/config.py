"""Central app configuration, loaded from environment variables (.env in dev)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Postgres
    database_url: str = "postgresql://postgres:postgres@db:5432/compliance_copilot"

    # Groq
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # Embeddings
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    # "sentence-transformers" (default, downloads the model above from HF on
    # first use) or "tfidf" (TF-IDF + truncated SVD, fit locally on the
    # corpus, zero external network calls). Use tfidf in environments with no
    # route to huggingface.co -- see README "known gaps".
    embedding_backend: str = "sentence-transformers"

    # Retrieval
    top_k_vector: int = 10
    top_k_bm25: int = 10
    # 8, not 6: testing the retention-schedule "two docs disagree" case
    # (NFS-POL-001's "7 years minimum" vs NFS-POL-011's governing "8 years")
    # showed the schedule's Annexure A chunk landing around rank 8 for a
    # plain question that doesn't name the schedule -- at top_k_final=6 the
    # generator would only ever see one side of the conflict.
    top_k_final: int = 8
    min_retrieval_score: float = 0.35  # tuned once real queries are running (task 5)

    # CORS
    frontend_origin: str = "http://localhost:3000"


settings = Settings()
