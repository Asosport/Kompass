"""Document ingestion and retrieval for meeting context.

Replaces the old ``unstructured`` dependency, which was installed without
its PDF/DOCX extras and so could not actually parse the formats people
upload. ``pypdf`` and ``python-docx`` are small and cover what consultants
share before a kickoff: PDF, Word, and plain text / markdown.
"""

from __future__ import annotations

import asyncio
import io
import logging
from pathlib import PurePath

from app import embeddings
from app.vectorstore import get_vector_store

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
CHUNK_CHARS = 900
# Documents shorter than this are passed to the LLM whole; longer ones are
# retrieved chunk-wise against the recent transcript.
INLINE_DOC_CHARS = 8000

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".txt", ".md", ".markdown", ".csv"}


class UnsupportedDocumentError(ValueError):
    pass


def extract_text(content: bytes, filename: str) -> str:
    suffix = PurePath(filename).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise UnsupportedDocumentError(
            f"Unsupported file type '{suffix or filename}'. "
            f"Supported: {', '.join(sorted(SUPPORTED_SUFFIXES))}."
        )
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        return "\n\n".join(p for p in pages if p)
    if suffix == ".docx":
        from docx import Document

        doc = Document(io.BytesIO(content))
        parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n\n".join(parts)
    return content.decode("utf-8", errors="replace")


def chunk_text(text: str, max_chars: int = CHUNK_CHARS) -> list[str]:
    """Split on paragraph boundaries, packing paragraphs up to ``max_chars``."""
    chunks: list[str] = []
    current = ""
    for para in (p.strip() for p in text.split("\n\n")):
        if not para:
            continue
        while len(para) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            cut = para.rfind(" ", 0, max_chars)
            cut = cut if cut > max_chars // 2 else max_chars
            chunks.append(para[:cut].strip())
            para = para[cut:].strip()
        if len(current) + len(para) + 2 > max_chars and current:
            chunks.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    return chunks


async def ingest_document(content: bytes, filename: str, meeting_id: str) -> str:
    """Extract text, index its chunks for ``meeting_id``, and return the text."""
    text = (await asyncio.to_thread(extract_text, content, filename)).strip()
    if not text:
        return ""
    store = await get_vector_store()
    chunks = chunk_text(text)
    vectors = await asyncio.to_thread(embeddings.embed_many, chunks)
    for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
        await store.upsert(
            item_id=f"{meeting_id}:doc:{filename}:{i}",
            payload={"meeting_id": meeting_id, "filename": filename, "text": chunk},
            vector=vector,
        )
    return text


async def context_for(meeting_id: str, full_document: str | None, query: str) -> str | None:
    """Document context to hand the LLM for ``query``.

    Short documents go in whole. Long ones are retrieved chunk-wise so the
    prompt stays bounded no matter how big the upload was.
    """
    if not full_document:
        return None
    if len(full_document) <= INLINE_DOC_CHARS or not query.strip():
        return full_document[:INLINE_DOC_CHARS]
    store = await get_vector_store()
    vector = await asyncio.to_thread(embeddings.embed_text, query[-4000:])
    hits = await store.search(query_vector=vector, meeting_id=meeting_id, limit=5)
    chunks = [h["payload"].get("text", "") for h in hits if h["payload"].get("text")]
    if not chunks:
        return full_document[:INLINE_DOC_CHARS]
    return "\n\n---\n\n".join(chunks)
