"""Offline embedding backend: TF-IDF + truncated SVD (classic LSA), fit once
on the corpus itself. No model download, no external network call.

Why this exists: the default backend (sentence-transformers) downloads
BAAI/bge-small-en-v1.5 from Hugging Face on first use, which needs outbound
access to huggingface.co. Some environments don't have that route (this
project was developed in a sandbox with an allowlisted network that excludes
huggingface.co). Rather than leave ingestion unverified, EMBEDDING_BACKEND=
tfidf swaps in this fully-local alternative -- weaker semantically than a
trained neural embedding model, but real vectors with real cosine-similarity
behavior, which is enough to validate the rest of the pipeline (chunking,
storage, hybrid retrieval, fusion, refusal thresholds). Switch back to
sentence-transformers in any environment with normal internet access.
"""
import pickle
from pathlib import Path

from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import Normalizer

from app.config import settings

MODEL_PATH = Path(__file__).resolve().parent / "tfidf_model.pkl"


def fit_and_save(texts: list[str]) -> None:
    """Fit on the full corpus of chunk texts (called once from ingest.py
    before embedding) and persist so query-time embedding uses the exact
    same fitted vectorizer/SVD -- required for the vectors to be comparable."""
    n_components = min(settings.embedding_dim, len(texts) - 1)
    pipeline = Pipeline(
        [
            ("tfidf", TfidfVectorizer(max_features=30000, ngram_range=(1, 2), sublinear_tf=True)),
            ("svd", TruncatedSVD(n_components=n_components, random_state=0)),
            ("normalize", Normalizer(copy=False)),
        ]
    )
    pipeline.fit(texts)
    with open(MODEL_PATH, "wb") as f:
        pickle.dump(pipeline, f)


def _load() -> Pipeline:
    if not MODEL_PATH.exists():
        raise RuntimeError(
            "TF-IDF embedding model not found at "
            f"{MODEL_PATH}. Run scripts/ingest.py first -- it fits the "
            "vectorizer on the corpus before embedding anything."
        )
    with open(MODEL_PATH, "rb") as f:
        return pickle.load(f)


def embed_texts(texts: list[str]) -> list[list[float]]:
    pipeline = _load()
    vectors = pipeline.transform(texts)
    return vectors.tolist()


def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0]
