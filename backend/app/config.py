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

    # Retrieval
    top_k_vector: int = 8
    top_k_bm25: int = 8
    top_k_final: int = 6
    min_retrieval_score: float = 0.35  # tuned once real queries are running (task 4/5)

    # CORS
    frontend_origin: str = "http://localhost:3000"


settings = Settings()
