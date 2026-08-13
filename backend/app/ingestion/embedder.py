"""Embedding entry point. Dispatches to one of two backends based on
EMBEDDING_BACKEND (see app/config.py):

- "sentence-transformers" (default): BAAI/bge-small-en-v1.5, downloaded from
  Hugging Face on first use. Use this in any normal environment.
- "tfidf": local TF-IDF+SVD, zero network calls (see tfidf_embedder.py).
  Use this only where huggingface.co isn't reachable.

Both backends are loaded/fit once per process and reused for both ingestion
(embedding chunks) and retrieval (embedding the user's query with the exact
same model/vectorizer -- required for cosine similarity to mean anything).
"""
from functools import lru_cache

from app.config import settings


@lru_cache(maxsize=1)
def _get_st_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(settings.embedding_model_name)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Batch-embed a list of chunk texts. bge-small-en-v1.5 recommends no
    special prefix for the passage/document side (only queries get a
    prefix -- see embed_query below)."""
    if settings.embedding_backend == "tfidf":
        from app.ingestion.tfidf_embedder import embed_texts as tfidf_embed_texts

        return tfidf_embed_texts(texts)
    model = _get_st_model()
    vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return [v.tolist() for v in vectors]


def embed_query(text: str) -> list[float]:
    """BGE models are trained with an instruction prefix on the query side
    for retrieval tasks -- using it measurably improves retrieval quality
    over embedding the bare query."""
    if settings.embedding_backend == "tfidf":
        from app.ingestion.tfidf_embedder import embed_query as tfidf_embed_query

        return tfidf_embed_query(text)
    model = _get_st_model()
    prefixed = f"Represent this sentence for searching relevant passages: {text}"
    vector = model.encode(prefixed, normalize_embeddings=True, show_progress_bar=False)
    return vector.tolist()
