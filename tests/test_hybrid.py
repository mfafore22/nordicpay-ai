from app.hybrid import BM25Index, reciprocal_rank_fusion, tokenize

CHUNKS = [
    "NordicPay Premium account has a monthly fee of €14.90 and airport lounge access.",
    "Card freeze: Open the app, go to Cards > Your Card > Freeze.",
    "Quick Loan: Maximum amount €25,000. Interest rate from 4.9% APR.",
]


def test_tokenize_drops_stopwords_and_case():
    assert tokenize("What is the APR on a Quick Loan?") == ["apr", "quick", "loan"]


def test_bm25_ranks_exact_keyword_match_first():
    idx = BM25Index(CHUNKS)
    assert idx.ranked("airport lounge")[0] == 0
    assert idx.ranked("APR")[0] == 2


def test_bm25_returns_nothing_without_shared_words():
    assert BM25Index(CHUNKS).ranked("football world cup") == []


def test_bm25_empty_corpus():
    assert BM25Index([]).ranked("anything") == []


def test_rrf_rewards_agreement_between_rankings():
    # doc 1 is 2nd in both lists; docs 0 and 3 are 1st in one list but last in the other.
    fused = reciprocal_rank_fusion([[0, 1, 2, 3], [3, 1, 2, 0]])
    assert fused[0] == 1


def test_rrf_keeps_docs_found_by_only_one_ranker():
    fused = reciprocal_rank_fusion([[0, 1], [2]])
    assert set(fused) == {0, 1, 2}
