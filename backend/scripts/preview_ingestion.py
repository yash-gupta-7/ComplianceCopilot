"""Preview what the ingestion parser derives for every doc in the corpus,
WITHOUT touching the database. Run this before `ingest.py` to sanity-check
doc-level metadata (entity/doc_type/version/status) and spot-check a couple
of documents' chunk breakdown.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ingestion.parser import parse_pdf  # noqa: E402

CORPUS_DIR = Path(__file__).resolve().parents[2] / "data" / "policy_corpus"


def main():
    pdfs = sorted(CORPUS_DIR.glob("*.pdf"))
    print(f"Found {len(pdfs)} PDFs in {CORPUS_DIR}\n")

    rows = []
    total_chunks = 0
    problems = []
    for path in pdfs:
        try:
            doc = parse_pdf(path)
        except Exception as e:
            problems.append(f"{path.name}: FAILED TO PARSE -- {e}")
            continue
        total_chunks += len(doc.chunks)
        if "UNKNOWN" in doc.entity:
            problems.append(f"{doc.filename}: entity not found via header, used fallback")
        if len(doc.chunks) < 5:
            problems.append(f"{doc.filename}: suspiciously few chunks ({len(doc.chunks)})")
        rows.append((doc.doc_code, doc.version, doc.status, doc.doc_type, doc.entity, len(doc.chunks), doc.title))

    # doc_code, version, status, doc_type, entity, #chunks, title
    col_widths = [14, 6, 11, 12, 42, 8]
    header = ["doc_code", "ver", "status", "doc_type", "entity", "#chunks"]
    print("  ".join(h.ljust(w) for h, w in zip(header, col_widths)))
    print("-" * (sum(col_widths) + 2 * len(col_widths)))
    for doc_code, version, status, doc_type, entity, n_chunks, title in rows:
        print(
            "  ".join(
                [
                    doc_code.ljust(col_widths[0]),
                    version.ljust(col_widths[1]),
                    status.ljust(col_widths[2]),
                    doc_type.ljust(col_widths[3]),
                    entity[: col_widths[4]].ljust(col_widths[4]),
                    str(n_chunks).ljust(col_widths[5]),
                ]
            )
            + f"  {title}"
        )

    print(f"\nTotal chunks across corpus: {total_chunks}")
    print(f"\n{'PROBLEMS FOUND:' if problems else 'No problems flagged.'}")
    for p in problems:
        print(" -", p)

    # Spot-check: print the full chunk breakdown for one plain doc and the
    # two trickiest docs (superseded, and the one with an extra "0.1" clause).
    for code in ("NFS-POL-002", "NFS-POL-001-A", "NFS-SUB-003", "NFS-POL-011"):
        match = next((p for p in pdfs if code in p.name), None)
        if not match:
            continue
        doc = parse_pdf(match)
        print(f"\n=== Chunk breakdown: {doc.doc_code} ({doc.title}) ===")
        for c in doc.chunks:
            label = c.clause_no or "(section)"
            print(f"  [{label:>10}] ({c.heading}) {c.text[:90]!r}{'...' if len(c.text) > 90 else ''}")


if __name__ == "__main__":
    main()
