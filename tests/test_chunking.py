from pathlib import Path

from app.chunking import split_into_facts

DOC = (Path(__file__).resolve().parents[1] / "financial_docs" / "nordicpay.txt").read_text(encoding="utf-8")


def test_one_chunk_per_paragraph():
    text = "Fact one.\n\nFact two.\n\n\n  \nFact three."
    assert split_into_facts(text) == ["Fact one.", "Fact two.", "Fact three."]


def test_nordicpay_doc_splits_into_one_chunk_per_fact():
    chunks = split_into_facts(DOC)
    assert len(chunks) == 24
    assert all(len(c) < 300 for c in chunks)
    assert chunks[1].startswith("NordicPay Plus account has a monthly fee of €4.90")


def test_long_paragraph_falls_back_to_fixed_size():
    long_para = " ".join(f"Sentence number {i} is here." for i in range(200))
    chunks = split_into_facts(long_para, max_chars=500, overlap=50)
    assert len(chunks) > 1
    assert all(len(c) <= 500 for c in chunks)
    # Nothing is lost: the last sentence is still in the last chunk.
    assert chunks[-1].endswith("Sentence number 199 is here.")


def test_every_eval_evidence_lands_in_a_single_chunk():
    """Each fact the eval looks for must sit whole in one chunk, or retrieval can't find it."""
    from evaluation.scoring import load_questions

    chunks = split_into_facts(DOC)
    for q in load_questions():
        if q.get("answerable", True):
            assert any(q["evidence"] in c for c in chunks), q["id"]
