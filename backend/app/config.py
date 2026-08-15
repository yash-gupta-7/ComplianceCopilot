"""Central app configuration, loaded from environment variables (.env in dev)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Postgres
    database_url: str = "postgresql://postgres:postgres@db:5432/compliance_copilot"

    # Groq
    groq_api_key: str = ""
    # Optional second Groq API key (separate account -> separate quota). If set,
    # a request that fails on the primary key because of a rate limit lands
    # here instead of failing the whole query -- see generator.py's
    # _create_completion. Leave blank to disable failover.
    groq_api_key_2: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    # Rough, editable estimate for query_history.estimated_cost_usd -- not
    # pulled from a billing API, just Groq's published per-token rate for
    # groq_model above (llama-3.3-70b-versatile: $0.59 / $0.79 per 1M tokens
    # in/out as of this writing). Update if the model or Groq's pricing changes.
    groq_input_cost_per_1k_tokens: float = 0.00059
    groq_output_cost_per_1k_tokens: float = 0.00079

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
    # Tuned against real queries in task 5. With the tfidf fallback backend this
    # signal is noisy -- a generic "adequate, relevant, and necessary" privacy
    # boilerplate chunk acts as a similarity attractor, giving some clearly
    # unanswerable questions (e.g. "CEO's favorite lunch spot") deceptively high
    # top-hit similarity (0.81), while a genuinely relevant but lower-salience
    # answer (the retention-period question's correct top hit) sits at 0.59-0.60.
    # 0.55 was picked as the best available cut given that overlap -- it is NOT
    # a clean separator and should be re-tuned once the real sentence-transformers
    # backend is verified (dense semantic embeddings shouldn't share this
    # lexical-boilerplate artifact). Because this signal is imperfect, the LLM's
    # own sufficient_context judgment (see generation/generator.py) is the
    # primary defense against ungrounded answers, not this threshold.
    min_retrieval_score: float = 0.55

    # CORS
    frontend_origin: str = "http://localhost:3000"


settings = Settings()
