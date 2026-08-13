"""Ingest every PDF in data/policy_corpus/ into Postgres: parse -> chunk ->
embed -> upsert. Idempotent -- re-running deletes and re-inserts each
document (matched by doc_code) rather than duplicating rows, so it's safe to
run again after editing the parser or adding new documents.

Usage (from backend/, with the venv active and DATABASE_URL pointed at a
running Postgres):
    PYTHONPATH=. python scripts/ingest.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.ingestion.embedder import embed_texts  # noqa: E402
from app.ingestion.parser import parse_pdf  # noqa: E402
from app.models import Chunk, Document  # noqa: E402

CORPUS_DIR = Path(__file__).resolve().parents[2] / "data" / "policy_corpus"
EMBED_BATCH_SIZE = 32


def main():
    Base.metadata.create_all(bind=engine)  # no-op if init.sql already ran

    pdfs = sorted(CORPUS_DIR.glob("*.pdf"))
    if not pdfs:
        print(f"No PDFs found in {CORPUS_DIR} -- nothing to ingest.")
        return

    print(f"Parsing {len(pdfs)} PDFs...")
    parsed_docs = [parse_pdf(path) for path in pdfs]

    if settings.embedding_backend == "tfidf":
        from app.ingestion.tfidf_embedder import fit_and_save

        print("EMBEDDING_BACKEND=tfidf -- fitting TF-IDF+SVD locally on the full corpus (no network call)...")
        all_texts = [c.text for doc in parsed_docs for c in doc.chunks]
        fit_and_save(all_texts)

    db = SessionLocal()
    t0 = time.time()
    total_chunks = 0

    for parsed in parsed_docs:

        # Idempotent re-ingest: wipe any existing rows for this doc_code first.
        existing = db.query(Document).filter(Document.doc_code == parsed.doc_code).one_or_none()
        if existing:
            db.execute(delete(Chunk).where(Chunk.document_id == existing.id))
            db.delete(existing)
            db.flush()

        doc = Document(
            doc_code=parsed.doc_code,
            title=parsed.title,
            filename=parsed.filename,
            entity=parsed.entity,
            doc_type=parsed.doc_type,
            version=parsed.version,
            status=parsed.status,
            source_path=f"data/policy_corpus/{parsed.filename}",
        )
        db.add(doc)
        db.flush()  # assigns doc.id

        # Embed in batches (sentence-transformers is happiest batched).
        texts = [c.text for c in parsed.chunks]
        embeddings: list[list[float]] = []
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            embeddings.extend(embed_texts(texts[i : i + EMBED_BATCH_SIZE]))

        for idx, (c, emb) in enumerate(zip(parsed.chunks, embeddings)):
            db.add(
                Chunk(
                    document_id=doc.id,
                    chunk_index=idx,
                    clause_no=c.clause_no,
                    heading=c.heading,
                    text=c.text,
                    token_count=len(c.text.split()),
                    doc_code=doc.doc_code,
                    entity=doc.entity,
                    doc_type=doc.doc_type,
                    status=doc.status,
                    embedding=emb,
                )
            )
        db.commit()
        total_chunks += len(parsed.chunks)
        print(f"  {parsed.doc_code:16s} {len(parsed.chunks):3d} chunks  {parsed.title}")

    elapsed = time.time() - t0
    print(f"\nIngested {len(pdfs)} documents, {total_chunks} chunks in {elapsed:.1f}s")

    db.close()


if __name__ == "__main__":
    main()
