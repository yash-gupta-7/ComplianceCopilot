"""Parses one policy PDF into document-level metadata + a list of chunks.

Relies on a consistent template observed across the corpus (verified by hand
against several sample PDFs before writing this):

- Every page's extracted text starts with a 3-line boilerplate header:
    "{entity}  |  {doc_code} v{version}  |  {classification}"
    "Fictional document created for a hiring exercise. Not legal or regulatory advice."
    "Page {n}"
  This is the most reliable source for entity/doc_code/version -- more
  reliable than the filename, which is the point: the corpus README warns
  entity differences only show up in the document header, not the filename.
- An optional "STATUS: CURRENT|SUPERSEDED|GUIDANCE - ..." line appears on
  documents worth flagging (superseded, entity-specific, guidance, a
  governing schedule). Plain current group policies omit it -- absence
  means current.
- Clauses are numbered "1.1", "4.3", or occasionally lettered "E.1"/"C.1"/
  "R.1" (Exceptions, Compliance, Document Review sections use letters).
  Section headings are numbered "1. Purpose and Scope" (single number).
  A handful of sections (Definitions, Revision History, Roles and
  Responsibilities, Related Documents, Annexures) aren't clause-numbered at
  all and are kept as one chunk per section instead.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

HEADER_RE = re.compile(
    r"^(?P<entity>.+?)\s*\|\s*(?P<code>NFS-[A-Z0-9\-]+)\s+v(?P<version>[\d.]+)\s*\|\s*(?P<classification>.+)$"
)
STATUS_RE = re.compile(r"STATUS:\s*(CURRENT|SUPERSEDED|GUIDANCE)")
CLAUSE_RE = re.compile(r"^(?P<num>\d+\.\d+|[A-Z]\.\d+)\s+(?P<rest>\S.*)$")
SECTION_HEADING_RE = re.compile(r"^(?P<num>\d+)\.\s+(?P<title>[A-Z].*)$")
BOILERPLATE_FINGERPRINT = "Fictional document created for a hiring exercise"

UNNUMBERED_HEADINGS = {
    "Definitions",
    "Revision History",
    "Roles and Responsibilities",
    "Exceptions and Waivers",
    "Compliance and Enforcement",
    "Document Review and Control",
    "Related Documents",
}

# Max chunk size before we re-split with overlap (chars, not tokens -- a
# rough proxy that's good enough at this corpus's clause lengths, which run
# well under this in practice; the few chunks that exceed it are mostly
# flattened tables, e.g. an Annexure or the Revision History block).
MAX_CHUNK_CHARS = 1500
OVERLAP_CHARS = 200

FILENAME_RE = re.compile(r"^(?P<code>[A-Z]+-[A-Z]+-\d+(?:-A)?)_v(?P<version>[\d.]+)_(?P<slug>.+)\.pdf$")


@dataclass
class ParsedChunk:
    clause_no: str | None
    heading: str | None
    text: str


@dataclass
class ParsedDocument:
    doc_code: str
    title: str
    entity: str
    version: str
    status: str
    doc_type: str
    filename: str
    chunks: list[ParsedChunk] = field(default_factory=list)


CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_line(line: str) -> str:
    """Strip non-printable control characters. pypdf renders the PDF's
    bullet glyph (a Wingdings-style bullet, not U+2022) as \\x7f -- replace
    it with a plain hyphen so 'Related Documents' lists read cleanly instead
    of leaving stray control bytes in stored/embedded text."""
    line = line.replace("\x7f", "-")
    return CONTROL_CHARS_RE.sub("", line)


def _page_lines(reader: PdfReader) -> tuple[list[str], re.Match | None]:
    """All lines from all pages, with the repeated 3-line header/footer
    boilerplate stripped from every page (it's noise, not content). Also
    returns the regex match captured from page 1's header line (before it
    gets stripped), since that's the doc's entity/doc_code/version source."""
    lines: list[str] = []
    header_match: re.Match | None = None
    for page in reader.pages:
        text = page.extract_text() or ""
        page_lines = [_clean_line(l) for l in text.split("\n")]
        # Drop the header block: line 0 (the "entity | code v.. | class" line),
        # the fingerprint disclaimer line, and the "Page N" line that follows it.
        i = 0
        if page_lines:
            m = HEADER_RE.match(page_lines[0].strip())
            if m:
                if header_match is None:
                    header_match = m
                i = 1
                if i < len(page_lines) and BOILERPLATE_FINGERPRINT in page_lines[i]:
                    i += 1
                if i < len(page_lines) and page_lines[i].strip().startswith("Page "):
                    i += 1
        lines.extend(page_lines[i:])
    return lines, header_match


def _infer_doc_type(doc_code: str, title: str, status_tag: str | None) -> str:
    if status_tag == "GUIDANCE":
        return "guide"
    if "-SOP-" in doc_code:
        return "procedure"
    if "-REG-" in doc_code:
        return "regulatory_calendar"
    if title.rstrip().endswith("Standard"):
        return "standard"
    if title.rstrip().endswith("Schedule"):
        return "schedule"
    return "policy"  # covers -POL- and -SUB- (entity-specific policies)


def _split_long_chunk(text: str) -> list[str]:
    if len(text) <= MAX_CHUNK_CHARS:
        return [text]
    parts = []
    start = 0
    while start < len(text):
        end = min(start + MAX_CHUNK_CHARS, len(text))
        parts.append(text[start:end])
        if end == len(text):
            break
        start = end - OVERLAP_CHARS
    return parts


def parse_pdf(path: Path) -> ParsedDocument:
    reader = PdfReader(str(path))
    lines, header_match = _page_lines(reader)

    # --- doc-level metadata, from the header line + filename fallback ---
    fname_match = FILENAME_RE.match(path.name)

    if header_match:
        entity = header_match.group("entity").strip()
        doc_code = header_match.group("code").strip()
        version = header_match.group("version").strip()
    elif fname_match:
        entity = "UNKNOWN (header not found, filename fallback used)"
        doc_code = fname_match.group("code")
        version = fname_match.group("version")
    else:
        raise ValueError(f"Could not determine doc_code/entity/version for {path.name}")

    full_text = "\n".join(lines)
    status_match = STATUS_RE.search(full_text)
    status_tag = status_match.group(1) if status_match else None
    status = "superseded" if status_tag == "SUPERSEDED" else "current"

    # Title = everything from the start of content up to (not including) the
    # "Document ID:" line, minus the entity-repeat line immediately before it.
    doc_id_idx = next((i for i, l in enumerate(lines) if l.strip().startswith("Document ID:")), None)
    if doc_id_idx is not None and doc_id_idx > 0:
        title_block = [l.strip() for l in lines[:doc_id_idx] if l.strip()]
        title = " ".join(title_block[:-1]) if len(title_block) > 1 else (title_block[0] if title_block else path.stem)
    else:
        title = fname_match.group("slug").replace("_", " ") if fname_match else path.stem

    doc_type = _infer_doc_type(doc_code, title, status_tag)

    # --- chunking pass ---
    chunks: list[ParsedChunk] = []
    front_matter_lines: list[str] = []
    buffer_lines: list[str] = []
    current_heading: str | None = None
    current_clause_no: str | None = None
    mode = "frontmatter"

    def flush():
        nonlocal buffer_lines
        if buffer_lines:
            text = " ".join(l.strip() for l in buffer_lines if l.strip()).strip()
            if text:
                for piece in _split_long_chunk(text):
                    chunks.append(ParsedChunk(clause_no=current_clause_no, heading=current_heading, text=piece))
        buffer_lines = []

    for line in lines:
        stripped = line.strip()
        if mode == "frontmatter":
            if stripped == "Revision History":
                front_text = " ".join(l.strip() for l in front_matter_lines if l.strip()).strip()
                if front_text:
                    chunks.append(ParsedChunk(clause_no=None, heading="Document Info", text=front_text))
                mode = "body"
                current_heading = "Revision History"
                buffer_lines = []
                continue
            front_matter_lines.append(line)
            continue

        if not stripped:
            continue
        if stripped in UNNUMBERED_HEADINGS or stripped.startswith("Annexure "):
            flush()
            current_heading = stripped
            current_clause_no = None
            continue
        m = SECTION_HEADING_RE.match(stripped)
        if m:
            flush()
            current_heading = stripped
            current_clause_no = None
            continue
        m2 = CLAUSE_RE.match(stripped)
        if m2:
            flush()
            current_clause_no = m2.group("num")
            buffer_lines = [m2.group("rest")]
            continue
        buffer_lines.append(stripped)
    flush()

    return ParsedDocument(
        doc_code=doc_code,
        title=title,
        entity=entity,
        version=version,
        status=status,
        doc_type=doc_type,
        filename=path.name,
        chunks=chunks,
    )
