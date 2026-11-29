import json
from pathlib import Path

from app import config
from app.cache import ResponseCache

REPO = Path(__file__).resolve().parents[1]


def test_temperature_is_zero():
    assert config.TEMPERATURE == 0


def test_cors_is_not_wildcard():
    assert "*" not in config.ALLOWED_ORIGINS


def test_cache_round_trip_and_ttl():
    c = ResponseCache(ttl=60)
    c.set("groq", "q", "ctx", "a")
    assert c.get("groq", "q", "ctx") == "a"
    assert c.get("groq", "q", "other ctx") is None
    c.ttl = 0
    assert c.get("groq", "q", "ctx") is None


def test_cache_does_not_store_question_text_or_write_to_disk(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    c = ResponseCache()
    c.set("groq", "my secret question", "ctx", "answer")
    assert "my secret question" not in json.dumps(c.cache)
    assert list(tmp_path.iterdir()) == []


def test_cache_is_bounded():
    c = ResponseCache(max_entries=3)
    for i in range(10):
        c.set("m", f"q{i}", "", "a")
    assert len(c.cache) == 3


def test_response_cache_file_not_in_repo():
    assert not (REPO / "response_cache.json").exists()
