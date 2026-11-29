"""In-memory response cache.

Deliberately NOT persisted to disk: questions can contain customer data, so
nothing about them is written anywhere. Entries are keyed by a SHA-256 hash of
(model, question, context) and only the answer text is kept. The cache is
lost on restart, which is fine for a cost/latency optimisation.
"""
import hashlib
import threading
import time


class ResponseCache:
    def __init__(self, ttl=3600, max_entries=1000):
        self.ttl = ttl
        self.max_entries = max_entries
        self.cache: dict[str, dict] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(model_id, question, context):
        raw = f"{model_id}|{question}|{context}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, model_id, question, context):
        key = self._key(model_id, question, context)
        with self._lock:
            entry = self.cache.get(key)
            if entry is None:
                return None
            if time.time() - entry["ts"] >= self.ttl:
                del self.cache[key]
                return None
            return entry["response"]

    def set(self, model_id, question, context, response):
        key = self._key(model_id, question, context)
        with self._lock:
            if len(self.cache) >= self.max_entries and key not in self.cache:
                oldest = min(self.cache, key=lambda k: self.cache[k]["ts"])
                del self.cache[oldest]
            self.cache[key] = {"response": response, "ts": time.time()}

    def clear(self):
        with self._lock:
            self.cache = {}

    def stats(self):
        now = time.time()
        with self._lock:
            valid = sum(1 for v in self.cache.values() if now - v["ts"] < self.ttl)
            return {"total": len(self.cache), "valid": valid}
