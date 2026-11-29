from evaluation.scoring import answer_is_correct, is_refusal, load_questions, retrieval_rank, summarize

from pathlib import Path

DOC = (Path(__file__).resolve().parents[1] / "financial_docs" / "nordicpay.txt").read_text(encoding="utf-8")


def test_question_set_shape():
    qs = load_questions()
    assert len(qs) == 34
    assert len({q["id"] for q in qs}) == 34
    assert sum(1 for q in qs if q.get("answerable", True) is False) == 6


def test_every_evidence_passage_exists_in_the_documents():
    """Guards against the eval silently drifting from the source documents."""
    for q in load_questions():
        if q.get("answerable", True):
            assert q["evidence"] in DOC, q["id"]


def test_refusal_detection():
    assert is_refusal("I don't have information about that.")
    assert is_refusal("Sorry, I do not have information on savings accounts.")
    assert not is_refusal("The monthly fee for Plus is €4.90.")


def test_answer_scoring():
    plus = {"question": "Plus fee?", "must_include": [["4.90", "4,90"]]}
    assert answer_is_correct(plus, "It costs €4.90 per month.")
    assert not answer_is_correct(plus, "It costs €14.00 per month.")
    assert not answer_is_correct(plus, "I don't have information about that. Maybe 4.90?")

    oos = {"question": "crypto?", "answerable": False}
    assert answer_is_correct(oos, "I don't have information about that.")
    assert not answer_is_correct(oos, "Yes, we offer Bitcoin trading.")


def test_short_tokens_match_whole_words_only():
    q = {"must_include": [["no"]]}
    assert answer_is_correct(q, "No, there is no penalty.")
    assert not answer_is_correct(q, "Yes, a penalty is charged on early repayment, see Nordic terms.")


def test_retrieval_rank():
    item = {"evidence": "Decision in 60 seconds"}
    assert retrieval_rank(item, ["foo", "Quick Loan: Decision in 60 seconds."]) == 2
    assert retrieval_rank(item, ["foo"]) is None


def test_summary_metrics():
    rows = [
        {"answerable": True, "retrieval_rank": 1, "correct": True, "refused": False, "latency_ms": 100},
        {"answerable": True, "retrieval_rank": None, "correct": False, "refused": True, "latency_ms": 300},
        {"answerable": False, "correct": True, "refused": True, "latency_ms": 200},
    ]
    s = summarize(rows)
    assert s["answer_accuracy"] == 0.5
    assert s["false_refusal_rate"] == 0.5
    assert s["correct_refusal_rate"] == 1.0
    assert s["retrieval_hit_at_k"] == 0.5
