"""Split documents into one chunk per fact.

The NordicPay documents are written as one fact per paragraph, separated by a
blank line. Splitting on those blank lines keeps every chunk small and about
one topic, which:
  * makes retrieval sharper (a chunk matches one question, not six),
  * keeps the LLM prompt short (much faster on the local CPU model),
  * makes retrieval metrics meaningful (top-3 of ~24 chunks, not of 4).

Paragraphs longer than max_chars (e.g. a future document with no blank lines)
fall back to fixed-size splitting so no chunk gets too big.
"""
import re


def split_into_facts(text: str, max_chars: int = 1000, overlap: int = 100) -> list[str]:
    chunks = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) <= max_chars:
            chunks.append(para)
        else:
            chunks.extend(_fixed_size(para, max_chars, overlap))
    return chunks


def _fixed_size(text: str, max_chars: int, overlap: int) -> list[str]:
    """Fallback: cut long text into max_chars windows, preferring sentence ends."""
    out, start = [], 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            cut = text.rfind(". ", start, end)
            if cut > start + max_chars // 2:
                end = cut + 1
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return out
