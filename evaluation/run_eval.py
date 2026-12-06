"""Offline evaluation of the NordicPay assistant.

Runs the 34 questions in evaluation/questions.jsonl through the same pipeline
the API uses (PII redaction -> FAISS retrieval -> LLM) and scores:

  * retrieval: does a top-k chunk contain the passage that answers the question?
  * answers:   does the answer contain the required facts (answerable questions)?
  * refusals:  does it decline the 6 out-of-scope questions, and how often does it
               wrongly decline answerable ones?

Usage (from the repo root):
    python -m evaluation.run_eval --retrieval-only      # no API key needed
    python -m evaluation.run_eval --model groq          # needs GROQ_API_KEY
    python -m evaluation.run_eval --model local-lora    # slow on CPU

Results are written to evaluation/results/<name>.json.
"""
import argparse
import json
import sys
import time
from pathlib import Path

from app.config import MAX_TOKENS, RETRIEVAL_MODE, TEMPERATURE
from app.pii import redact
from evaluation.scoring import answer_is_correct, is_refusal, load_questions, retrieval_rank, summarize

RESULTS_DIR = Path(__file__).parent / "results"


def _fmt(key, value):
    if isinstance(value, float) and (key.endswith(("rate", "accuracy")) or key.startswith("retrieval_hit")):
        return f"{value:.1%}"
    if isinstance(value, float) and key.startswith("retrieval"):
        return f"{value:.3f}"
    return value


def main():
    # Windows consoles default to cp1252 and crash on characters like "→" in answers.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="groq", help="groq | openai | local-lora")
    ap.add_argument("--top-k", type=int, default=3)
    ap.add_argument("--retriever", choices=["faiss", "bm25", "hybrid"], default=None,
                    help="ranking method (default: RETRIEVAL_MODE from config)")
    ap.add_argument("--retrieval-only", action="store_true", help="skip the LLM, score retrieval only")
    args = ap.parse_args()

    from app.rag_setup import RAGPipeline
    rag = RAGPipeline()
    models = None
    if not args.retrieval_only:
        from app.model_manager import ModelManager
        models = ModelManager()

    questions = load_questions()
    rows = []
    for item in questions:
        question, _ = redact(item["question"])
        answerable = item.get("answerable", True)
        row = {"id": item["id"], "category": item["category"], "question": item["question"], "answerable": answerable}

        t0 = time.time()
        sources = rag.retrieve(question, args.top_k, mode=args.retriever)
        chunks = [s["text"] for s in sources]
        row["top_similarity"] = sources[0]["similarity"] if sources else None
        if answerable:
            row["retrieval_rank"] = retrieval_rank(item, chunks)

        if models is not None:
            result = models.generate(args.model, question, "\n".join(chunks))
            answer = result["answer"] if isinstance(result, dict) else result
            row["latency_ms"] = int((time.time() - t0) * 1000)
            row["answer"] = answer
            row["refused"] = is_refusal(answer)
            row["correct"] = answer_is_correct(item, answer)
            mark = "PASS" if row["correct"] else "FAIL"
            print(f"[{mark}] #{item['id']:>2} {item['question']}\n        -> {answer[:160]!r}")
        else:
            print(f"#{item['id']:>2} rank={row.get('retrieval_rank')} sim={row['top_similarity']} {item['question']}")
        rows.append(row)

    summary = summarize(rows)
    retriever = args.retriever or RETRIEVAL_MODE
    name = f"retrieval_{retriever}" if args.retrieval_only else args.model
    summary.update({"model": None if args.retrieval_only else args.model, "top_k": args.top_k, "retriever": retriever,
                    "temperature": TEMPERATURE, "max_tokens": MAX_TOKENS})

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{name}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n| Metric | Value |\n|---|---|")
    for k, v in summary.items():
        print(f"| {k} | {_fmt(k, v)} |")
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
