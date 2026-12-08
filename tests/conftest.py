"""Shared fixtures. The real RAG pipeline and LLMs are replaced with fakes so the
suite runs in seconds, offline, without torch or an API key."""
import pytest
from fastapi.testclient import TestClient

from app import main


class FakeRAG:
    def __init__(self):
        self.queries = []

    def retrieve(self, query, top_k=3):
        self.queries.append(query)
        return [{"text": "NordicPay Plus account has a monthly fee of €4.90.", "similarity": 0.71, "source": "nordicpay.txt"}][:top_k]

    def doc_count(self):
        return 1

    def build(self):
        pass


class FakeModels:
    def __init__(self):
        self.calls = []

    def generate(self, model_id, question, context):
        if model_id not in {"groq", "openai", "local-lora"}:
            raise ValueError(f"Unknown model: {model_id}")
        self.calls.append({"model_id": model_id, "question": question, "context": context})
        return {"answer": f"answer #{len(self.calls)}", "used_context": True}


@pytest.fixture
def fake_rag():
    return FakeRAG()


@pytest.fixture
def fake_models():
    return FakeModels()


@pytest.fixture
def client(fake_rag, fake_models):
    main.app.dependency_overrides[main.get_rag] = lambda: fake_rag
    main.app.dependency_overrides[main.get_models] = lambda: fake_models
    main.cache.clear()
    main.limiter.reset()
    with TestClient(main.app) as c:
        yield c
    main.app.dependency_overrides.clear()
