from __future__ import annotations

import asyncio
import io

import pytest
from docx import Document

from app import documents


def test_chunking_respects_limit_and_keeps_text() -> None:
    text = "\n\n".join(f"Paragraph {i} " + "word " * 60 for i in range(10))
    chunks = documents.chunk_text(text, max_chars=500)
    assert all(len(c) <= 500 for c in chunks)
    assert "Paragraph 9" in chunks[-1]


def test_extracts_docx_paragraphs_and_tables() -> None:
    doc = Document()
    doc.add_paragraph("Scope: revenue dashboard")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Owner"
    table.rows[0].cells[1].text = "CFO"
    buf = io.BytesIO()
    doc.save(buf)
    text = documents.extract_text(buf.getvalue(), "brief.docx")
    assert "revenue dashboard" in text and "Owner | CFO" in text


def test_rejects_unsupported_type() -> None:
    with pytest.raises(documents.UnsupportedDocumentError):
        documents.extract_text(b"\x00", "slides.pptx")


def test_retrieval_is_scoped_to_the_meeting() -> None:
    long_doc = "\n\n".join(
        ["The data warehouse is Snowflake and refreshes nightly."] + ["Filler paragraph about nothing."] * 400
    )

    async def run() -> str | None:
        await documents.ingest_document(long_doc.encode(), "a.txt", "meeting-a")
        await documents.ingest_document(b"Snowflake Snowflake Snowflake warehouse", "b.txt", "meeting-b")
        return await documents.context_for("meeting-a", long_doc, "which warehouse, Snowflake?")

    ctx = asyncio.run(run())
    assert ctx is not None
    assert "refreshes nightly" in ctx
    assert "Snowflake Snowflake Snowflake" not in ctx
