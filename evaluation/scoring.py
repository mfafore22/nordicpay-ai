"""Scoring rules for the offline evaluation. Pure functions, unit-tested."""
import json
import re
from pathlib import Path

QUESTIONS_PATH = Path(__file__).parent / "questions.jsonl"

# Phrases that count as "the assistant declined to answer".
REFUSAL_MARKERS = [
    "don't have information",
    "do not have information",
    "don't have any information",
    "no information about",
    "not able to find",
    "isn't mentioned",
    "is not mentioned",
    "not in the provided",
    "not provided in",
]


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip()


def is_refusal(answer: str) -> bool:
    a = _norm(answer)
    return any(m in a for m in REFUSAL_MARKERS)


def _contains(answer: str, phrase: str) -> bool:
    a, p = _norm(answer), _norm(phrase)
    # Short tokens ("no", "5") must match as whole words, not inside other words.
    if len(p) <= 3 and re.fullmatch(r"[\w€]+", p):
        return re.search(rf"(?<![\w]){re.escape(p)}(?![\w])", a) is not None
    return p in a


def answer_is_correct(item: dict, answer: str) -> bool:
    """Answerable: every must_include group has at least one alternative present,
    and the answer is not a refusal. Out-of-scope: the answer is a refusal."""
    if not item.get("answerable", True):
        return is_refusal(answer)
    if is_refusal(answer):
        return False
    return all(any(_contains(answer, alt) for alt in group) for group in item["must_include"])


def retrieval_rank(item: dict, chunks: list[str]) -> int | None:
    """1-based rank of the first retrieved chunk containing the evidence text."""
    evidence = _norm(item["evidence"])
    for i, chunk in enumerate(chunks, start=1):
        if evidence in _norm(chunk):
            return i
    return None


def summarize(rows: list[dict]) -> dict:
    """Aggregate per-question rows produced by run_eval into headline metrics."""
    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    out: dict = {"n_questions": len(rows), "n_answerable": len(answerable), "n_out_of_scope": len(unanswerable)}

    ranks = [r.get("retrieval_rank") for r in answerable]
    if answerable and "retrieval_rank" in answerable[0]:
        out["retrieval_hit_at_1"] = sum(1 for k in ranks if k == 1) / len(answerable)
        out["retrieval_hit_at_k"] = sum(1 for k in ranks if k) / len(answerable)
        out["retrieval_mrr"] = sum(1 / k for k in ranks if k) / len(answerable)

    if rows and "correct" in rows[0]:
        out["answer_accuracy"] = sum(r["correct"] for r in answerable) / max(len(answerable), 1)
        out["false_refusal_rate"] = sum(r["refused"] for r in answerable) / max(len(answerable), 1)
        out["correct_refusal_rate"] = sum(r["refused"] for r in unanswerable) / max(len(unanswerable), 1)
        out["overall_accuracy"] = sum(r["correct"] for r in rows) / len(rows)
        lat = sorted(r["latency_ms"] for r in rows)
        out["latency_p50_ms"] = lat[len(lat) // 2]
        out["latency_p95_ms"] = lat[min(len(lat) - 1, int(round(0.95 * (len(lat) - 1))))]
    return out
