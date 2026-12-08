import logging
import time
from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from app.cache import ResponseCache
from app.config import (
    ALLOWED_ORIGINS,
    CACHE_TTL,
    MAX_QUESTION_LENGTH,
    RATE_LIMIT_PER_MINUTE,
    RETRIEVAL_MODE,
    get_available_models,
)
from app.pii import redact
from app.rate_limit import RateLimiter

logger = logging.getLogger("nordicpay")

GREETINGS = {"hi", "hello", "hey", "hola", "greetings", "good morning", "good afternoon", "good evening"}


# --- Dependencies (lazy, so tests can override them without loading models) ---

@lru_cache
def get_rag():
    from app.rag_setup import RAGPipeline
    return RAGPipeline()


@lru_cache
def get_models():
    from app.model_manager import ModelManager
    return ModelManager()


cache = ResponseCache(ttl=CACHE_TTL)
limiter = RateLimiter(max_requests=RATE_LIMIT_PER_MINUTE, window_seconds=60)


def rate_limit(request: Request):
    client = request.client.host if request.client else "unknown"
    if not limiter.allow(client):
        raise HTTPException(status_code=429, detail="Too many requests. Please wait a minute and try again.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("NordicPay AI backend starting...")
    print(f"Available models: {[m['id'] for m in get_available_models()]}")
    print(f"Allowed CORS origins: {ALLOWED_ORIGINS}")
    rag = app.dependency_overrides.get(get_rag, get_rag)()
    print(f"RAG chunks: {rag.doc_count()}")
    yield


app = FastAPI(title="NordicPay AI", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)
    model_id: str = "groq"
    use_rag: bool = True
    top_k: int = Field(default=3, ge=1, le=10)

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("question must not be empty")
        return v


class ChatResponse(BaseModel):
    answer: str
    model_used: str
    from_cache: bool
    sources: list = []
    reasoning: list = []
    latency_ms: int = 0
    pii_redacted: list[str] = []


@app.post("/api/chat", response_model=ChatResponse, dependencies=[Depends(rate_limit)])
async def chat(req: ChatRequest, rag=Depends(get_rag), models=Depends(get_models)):
    start = time.time()
    steps = []  # what actually happened for this request, shown in the UI

    def add_step(action: str, detail: str):
        steps.append({"step": len(steps) + 1, "action": action, "detail": detail})

    # 1. Strip personal data first. Nothing below this line (retrieval, cache,
    #    LLM API, logs) ever sees the raw question.
    question, pii_types = redact(req.question)
    if pii_types:
        add_step("Removed personal data", f"Redacted before processing: {', '.join(pii_types)}")

    is_greeting = question.lower().strip().rstrip("!?.") in GREETINGS

    # 2. Retrieval
    context = ""
    sources = []
    if is_greeting:
        add_step("Greeting detected", "Skipped document search")
    elif req.use_rag:
        t = time.time()
        sources = rag.retrieve(question, req.top_k)
        context = "\n".join(s["text"] for s in sources)
        best = max((s["similarity"] for s in sources), default=0)
        add_step(
            "Searched documents",
            f"{len(sources)} passages via {RETRIEVAL_MODE}, best similarity {best:.2f}, "
            f"{int((time.time() - t) * 1000)} ms",
        )
    else:
        add_step("Document search off", "Answering without context")

    def respond(answer: str, from_cache: bool):
        return ChatResponse(
            answer=answer,
            model_used=req.model_id,
            from_cache=from_cache,
            sources=sources,
            reasoning=steps,
            latency_ms=int((time.time() - start) * 1000),
            pii_redacted=pii_types,
        )

    # 3. Cache
    if not is_greeting:
        cached = cache.get(req.model_id, question, context)
        if cached:
            add_step("Cache hit", "Same question and passages seen before; no model call")
            return respond(cached, from_cache=True)

    # 4. Generate
    t = time.time()
    try:
        result = models.generate(req.model_id, question, context)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("Generation failed for model %s", req.model_id)
        raise HTTPException(status_code=502, detail="Generation failed. Please try again.")

    answer = result["answer"] if isinstance(result, dict) else result

    if is_greeting:
        add_step("Sent welcome message", "No model call")
    else:
        add_step("Generated answer", f"{req.model_id}, {int((time.time() - t) * 1000)} ms")
        cache.set(req.model_id, question, context, answer)

    return respond(answer, from_cache=False)


@app.get("/api/models")
async def list_models():
    return {"models": get_available_models()}


@app.get("/api/cache/stats")
async def cache_stats():
    return cache.stats()


@app.post("/api/cache/clear")
async def clear_cache():
    cache.clear()
    return {"status": "cleared"}


@app.get("/api/rag/stats")
async def rag_stats(rag=Depends(get_rag)):
    return {"documents": rag.doc_count()}


@app.post("/api/rag/rebuild")
async def rebuild_rag(rag=Depends(get_rag)):
    rag.build()
    return {"status": "rebuilt", "documents": rag.doc_count()}


@app.get("/api/health")
async def health(rag=Depends(get_rag)):
    return {
        "status": "ok",
        "models": [m["id"] for m in get_available_models()],
        "rag_docs": rag.doc_count(),
    }
