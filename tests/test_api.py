from app import main
from app.config import MAX_QUESTION_LENGTH
from app.rate_limit import RateLimiter


def ask(client, question="What is the monthly fee for Plus?", **kw):
    return client.post("/api/chat", json={"question": question, "model_id": "groq", **kw})


def test_chat_returns_answer_and_sources(client, fake_models):
    r = ask(client)
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "answer #1"
    assert body["from_cache"] is False
    assert body["sources"][0]["similarity"] == 0.71
    assert "4.90" in fake_models.calls[0]["context"]


def test_repeat_question_is_served_from_cache(client, fake_models):
    ask(client)
    r = ask(client)
    assert r.json()["from_cache"] is True
    assert len(fake_models.calls) == 1


def test_pii_is_removed_before_retrieval_and_llm(client, fake_rag, fake_models):
    q = "My name is Anna Virtanen, IBAN FI21 1234 5600 0007 85, email anna@example.com. Why was I charged?"
    r = ask(client, q)
    assert r.status_code == 200
    sent = fake_models.calls[0]["question"]
    for secret in ["Anna", "Virtanen", "FI21", "anna@example.com"]:
        assert secret not in sent
        assert secret not in fake_rag.queries[0]
    assert set(r.json()["pii_redacted"]) == {"EMAIL", "IBAN", "NAME"}


def test_greeting_skips_retrieval(client, fake_rag):
    r = ask(client, "Hello!")
    assert r.status_code == 200
    assert fake_rag.queries == []


def test_question_too_long_is_rejected(client, fake_models):
    r = ask(client, "a" * (MAX_QUESTION_LENGTH + 1))
    assert r.status_code == 422
    assert fake_models.calls == []


def test_empty_question_is_rejected(client):
    assert ask(client, "   ").status_code == 422


def test_top_k_is_bounded(client):
    assert ask(client, top_k=1000).status_code == 422


def test_unknown_model_returns_400(client):
    r = client.post("/api/chat", json={"question": "fees?", "model_id": "nope"})
    assert r.status_code == 400


def test_rate_limit_returns_429(client, monkeypatch):
    monkeypatch.setattr(main, "limiter", RateLimiter(max_requests=2, window_seconds=60))
    assert ask(client, "q1").status_code == 200
    assert ask(client, "q2").status_code == 200
    assert ask(client, "q3").status_code == 429


def test_cors_allows_frontend_origin(client):
    r = client.options("/api/chat", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_blocks_other_origins(client):
    r = client.options("/api/chat", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_steps_describe_what_really_happened(client):
    steps = ask(client, "My email is a@b.com, what does Plus cost?").json()["reasoning"]
    actions = [s["action"] for s in steps]
    assert actions == ["Removed personal data", "Searched documents", "Generated answer"]
    assert [s["step"] for s in steps] == [1, 2, 3]
    assert "EMAIL" in steps[0]["detail"]
    assert "best similarity 0.71" in steps[1]["detail"]
    assert "groq" in steps[2]["detail"]


def test_steps_report_cache_hit(client):
    ask(client)
    actions = [s["action"] for s in ask(client).json()["reasoning"]]
    assert actions == ["Searched documents", "Cache hit"]


def test_default_model_is_groq(client, fake_models):
    client.post("/api/chat", json={"question": "fees?"})
    assert fake_models.calls[0]["model_id"] == "groq"
