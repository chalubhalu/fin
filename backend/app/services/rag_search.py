"""Local BM25 document chunking, tokenization, and scoring helpers."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Any

from app.db.models import DocumentChunk, VaultDocument

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def term_freq_json(text: str) -> tuple[str, int]:
    tokens = tokenize(text)
    counts = Counter(tokens)
    return json.dumps(dict(counts)), len(tokens)


def chunk_text(text: str, max_chars: int = 900) -> list[str]:
    cleaned = text.strip()
    if not cleaned:
        return []
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    chunks: list[str] = []
    buf: list[str] = []
    buf_len = 0
    for ln in lines:
        if buf and buf_len + len(ln) + 1 > max_chars:
            chunks.append("\n".join(buf))
            buf = [ln]
            buf_len = len(ln)
        else:
            buf.append(ln)
            buf_len += len(ln) + 1
    if buf:
        chunks.append("\n".join(buf))
    return chunks


def rank_bm25_chunks(
    q_tokens: list[str],
    chunks: list[DocumentChunk],
    docs: dict[str, VaultDocument],
    *,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Score document chunks using BM25 + source-type boost and format citations."""
    if not chunks or not q_tokens:
        return []

    n_docs = len(chunks)
    avg_dl = sum(max(1, c.token_count) for c in chunks) / n_docs
    k1 = 1.5
    b = 0.75

    parsed_tfs: list[tuple[DocumentChunk, dict[str, int]]] = []
    df: Counter[str] = Counter()
    unique_q = list(dict.fromkeys(q_tokens))
    for c in chunks:
        tf = json.loads(c.term_freq_json or "{}")
        parsed_tfs.append((c, tf))
        for qt in unique_q:
            if tf.get(qt, 0) > 0:
                df[qt] += 1

    scored: list[tuple[float, DocumentChunk, VaultDocument]] = []
    for c, tf in parsed_tfs:
        dl = max(1, c.token_count)
        score = 0.0
        for qt in unique_q:
            freq = tf.get(qt, 0)
            if freq <= 0:
                continue
            idf = math.log((n_docs - df[qt] + 0.5) / (df[qt] + 0.5) + 1.0)
            num = freq * (k1 + 1.0)
            den = freq + k1 * (1.0 - b + b * (dl / avg_dl))
            score += idf * (num / den)

        if score <= 0:
            continue

        doc = docs[c.document_id]
        if c.source_type == "user_note":
            score *= 1.6
        elif c.source_type == "sub_document":
            score *= 1.35
        elif c.source_type == "structured_summary":
            score *= 1.25
        score += 0.01 * doc.version_number
        scored.append((score, c, doc))

    scored.sort(key=lambda item: (item[0], item[2].document_date, item[2].version_number), reverse=True)

    citations: list[dict[str, Any]] = []
    for score, c, doc in scored[: max(1, min(20, top_k))]:
        snippet = c.content.strip().replace("\n", " ")
        if len(snippet) > 260:
            snippet = snippet[:257] + "..."
        page_m = re.search(r"pp?\.\s*(\d+)", c.section_label or "")
        page_start = int(page_m.group(1)) if page_m else None
        citation_label = (
            f"{doc.title} › {c.section_label}"
            if c.source_type == "sub_document"
            else c.section_label
        )
        citations.append(
            {
                "document_id": doc.id,
                "title": doc.title,
                "category": doc.category,
                "document_date": doc.document_date,
                "version_number": doc.version_number,
                "section_label": c.section_label,
                "citation_label": citation_label,
                "page_start": page_start,
                "snippet": snippet,
                "score": round(score, 3),
                "is_user_note": c.source_type == "user_note",
            }
        )
    return citations
