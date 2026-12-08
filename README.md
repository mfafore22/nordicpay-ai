# NordicPay AI Banking Assistant

[![tests](https://github.com/mfafore22/nordicpay-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/mfafore22/nordicpay-ai/actions/workflows/tests.yml)

A RAG-powered banking assistant that answers customer questions from NordicPay's own documentation, and says so when the documentation doesn't cover the question.

## Evaluation results

Offline evaluation on 34 hand-written questions ([evaluation/questions.jsonl](evaluation/questions.jsonl)): 28 answerable from the documents, 6 deliberately out of scope. Temperature 0, top-k 3.

| Stage | Metric | Score |
|-------|--------|-------|
| Retrieval (FAISS, all-MiniLM-L6-v2) | Hit@1 | **89.3%** (25/28) |
| | Hit@3 | 100% (28/28) |
| | MRR | 0.946 |
| Generation (Groq gpt-oss-20b) | Answer accuracy | **100%** (28/28) |
| | Correct refusal rate (out of scope) | **100%** (6/6) |
| | False refusal rate | 0% (0/28) |
| | Latency p50 / p95 | 0.5 s / 2.5 s |

### What changed with one-fact-per-chunk

The document used to be cut every 1,000 characters (4 chunks, ~6 facts each). It is now split on paragraph breaks, one fact per chunk (24 chunks, [app/chunking.py](app/chunking.py)). Same questions, same model:

| Metric | 4 large chunks | 24 one-fact chunks |
|--------|----------------|--------------------|
| Retrieval Hit@1 | 78.6% | **89.3%** |
| Retrieval MRR | 0.887 | **0.946** |
| Hit@3 | 100%, but top 3 of 4 chunks = 75% of the document | 100%, top 3 of 24 chunks |
| Groq answer accuracy | 100% | 100% |
| Groq latency p50 / p95 | 5.5 s / 6.6 s | 0.5 s / 2.5 s |
| Prompt size per question | ~550-850 tokens | ~120-250 tokens |

Two notes on these numbers:
- Part of the latency drop is the shorter prompt, and part is likely lower load on Groq on the day of the run, so read it as "much faster", not exactly 10x.
- Checking answers by hand: with large chunks, one passing answer went beyond the source (for a €15,000 renovation loan it said collateral is required *above* €20,000, which the document never says). With one fact per chunk it now answers only what the document states.

The 3 questions where the right fact ranked second (#3, #4, #6) are about account types; several chunks mention Basic/Plus/Premium and compete. All three are still in the top 3.

### FAISS vs BM25 vs hybrid

Keyword search (BM25) was added next to FAISS, plus a hybrid that merges both rankings with Reciprocal Rank Fusion ([app/hybrid.py](app/hybrid.py)). Same 28 answerable questions, top-3:

| Retriever | Hit@1 | Hit@3 | MRR |
|-----------|-------|-------|-----|
| FAISS (meaning) | 89.3% | **100%** | **0.946** |
| BM25 (keywords) | 89.3% | 92.9% | 0.911 |
| Hybrid (RRF) | 89.3% | **100%** | 0.940 |

Hybrid fixed the two keyword-heavy questions (#3 Premium price, #6 airport lounge) but ranked two others lower (#2 Plus price, #16 account opening), so it came out even. With 28 questions, one question is 3.6%, so none of these differences is strong evidence. **FAISS stays the default**; switch with `RETRIEVAL_MODE=faiss|bm25|hybrid`. Hybrid is worth re-testing once there are more documents and harder questions.

**Read 100% with care.** The questions are close in wording to the document, so this set is easy. Next steps are harder questions (paraphrases, multi-fact, near-miss out-of-scope).

**Why it's "retrieval similarity", not "confidence":** in this run, the out-of-scope question *"What is the interest rate on a NordicPay savings account?"* had a top similarity of 0.586, higher than 10 of the 28 answerable questions (with the old large chunks: higher than 25 of 28). A similarity score says a passage looks related, not that the answer is in it.

How each metric is scored ([evaluation/scoring.py](evaluation/scoring.py)):

- **Retrieval hit@k**: one of the top-k retrieved chunks contains the exact passage that answers the question.
- **Answer accuracy**: the answer contains every required fact (e.g. `€4.90`, `24 hours`) and is not a refusal.
- **Correct refusal rate**: the share of out-of-scope questions where the assistant said it doesn't have the information.
- **False refusal rate**: the share of answerable questions where it refused anyway.

Reproduce:

```bash
python -m evaluation.run_eval --retrieval-only   # retrieval only, no API key needed
python -m evaluation.run_eval --model groq       # full pipeline, needs GROQ_API_KEY
```

Per-question results are saved to `evaluation/results/`.

---

## 1. What did you build and why?

**What:** A conversational assistant for banking customers that answers questions about accounts, cards, loans and policies.

**Why:** FAQ pages make people search by hand. This gives natural-language answers with the source passages shown next to each answer.

**Key capabilities:**
- Answers only from the provided documents, and says so ("I don't have information about that") when it can't. This is enforced by the system prompt, not guaranteed, which is why it is measured in the evaluation above.
- Shows the retrieved source passages and their **retrieval similarity**.
- Removes personal data (IBANs, card numbers, emails, phone numbers, names) before the question is processed or sent to an external LLM.
- Supports multiple LLM backends: the Groq API for speed, and a local fine-tuned model for privacy.

---

## 2. How does the solution work?

```
User question
     |
     v
+--------------------+
|  Input guardrails  |  --> length limit, rate limit, PII redaction
+--------------------+
     |
     v
+--------------------+
|   RAG retrieval    |  --> top-k chunks from FAISS
+--------------------+
     |
     v
+--------------------+
|   LLM generation   |  --> answer from context only (temperature 0)
+--------------------+
     |
     v
Answer + sources + retrieval similarity
```

| Component | Technology | Purpose |
|-----------|------------|---------|
| Frontend | SvelteKit | Chat interface with model selection |
| Backend | FastAPI | API routing, guardrails, caching, RAG pipeline |
| Vector store | FAISS | Semantic search over document chunks |
| Keyword search | BM25 (rank-bm25) | Optional, alone or fused with FAISS (`RETRIEVAL_MODE`) |
| Embeddings | sentence-transformers (all-MiniLM-L6-v2) | Local, free embeddings |
| LLM (API) | Groq `openai/gpt-oss-20b` (set with `GROQ_MODEL`) | ~0.5-2.5 s responses |
| LLM (local) | TinyLlama 1.1B + LoRA | Privacy-preserving, fine-tuned (experimental) |

**Data flow:**
1. The user submits a question (max 500 characters, max 20 requests per minute per IP).
2. Personal data is replaced with placeholders such as `[IBAN]` and `[EMAIL]`. Retrieval, the cache and the LLM only ever see the redacted text.
3. The RAG step retrieves the top 3 document chunks.
4. The context and question go to the selected LLM.
5. The answer is shown with its source passages and retrieval similarity.

### What "retrieval similarity" means

Each source is shown with `similarity = 1 / (1 + L2 distance)` between the question embedding and the chunk embedding. It tells you how close the best source is to the question. **It is not a confidence score for the answer.** A high similarity with a wrong answer is possible, and so is a low similarity with a right one.

---

## 3. Key technical decisions

### Decision 1: RAG + fine-tuning (not just one)

| Approach | Chose? | Reasoning |
|----------|--------|-----------|
| Pure RAG | No | Relies entirely on retrieval quality |
| Pure fine-tuning | No | Hard to update, hallucination risk |
| Combined | Yes | RAG provides facts, fine-tuning teaches tone/format |

### Decision 2: TinyLlama 1.1B for the local model

- Runs on CPU (no GPU required)
- Small enough for demonstration
- LoRA fine-tuning keeps the adapter small (~9MB)
- Tradeoff: slow and weak on CPU (see "Local model status" below)

### Decision 3: Groq as the primary API

- Free tier available
- Fast: ~0.5 s median in the evaluation
- OpenAI-compatible API
- Tradeoff: the question is sent to an external server, which is why PII is redacted first

### Decision 4: FAISS for the vector store

- No external database needed
- Fast similarity search
- Persists to disk
- Tradeoff: in-memory, not suitable for millions of documents

### Decision 5: Temperature 0

- The same question always gets the same answer
- Evaluation scores are reproducible
- Tradeoff: less varied phrasing, which doesn't matter for banking answers

### Decision 6: In-memory response cache

- Cuts API cost and latency for repeated questions
- Kept in memory only, never written to disk, because questions can contain customer data
- Entries are keyed by a SHA-256 hash of (model, redacted question, context), and only the answer is stored

---

## 4. Security and privacy

| Control | Implementation |
|---------|----------------|
| CORS | Only origins in `ALLOWED_ORIGINS` (default `http://localhost:5173`), no wildcard |
| PII redaction | [app/pii.py](app/pii.py): IBAN, card number, email, phone number, and names after phrases like "my name is". Runs before retrieval, caching and the LLM call |
| Input limits | Questions are 1-500 characters, `top_k` is 1-10 (422 otherwise) |
| Rate limiting | 20 chat requests per minute per client IP (429 otherwise) |
| No stored questions | The cache is memory-only and stores a hash key and the answer, never the question |
| Error messages | Internal errors are logged server-side, and the client gets a generic message |

**Limits of these controls (honest version):**
- PII redaction uses regular expressions. It catches structured data (IBAN, card, email, phone) well, but only catches names introduced by a phrase ("my name is Anna"). A bare name in a sentence will not be caught. Production should use a trained NER model (e.g. Microsoft Presidio).
- The rate limiter is in-process. With several workers or instances it needs Redis or an API gateway.
- The admin endpoints (`/api/cache/clear`, `/api/rag/rebuild`) have no authentication. That is acceptable for a demo and not for production.

---

## 5. Where can this solution fail?

| Failure mode | Cause | Mitigation |
|--------------|-------|------------|
| Wrong answer | Relevant chunk not retrieved | Sources shown to the user; retrieval hit rate measured in the evaluation |
| Answer goes beyond the documents | The LLM ignores the instruction | Strict system prompt, temperature 0, refusal rate measured in the evaluation |
| Wrongly refuses | The answer is in the documents, but the model says it doesn't know | False refusal rate measured in the evaluation |
| Slow response | Local model on CPU | Use the Groq API; "Thinking..." indicator |
| Outdated info | Documents not updated | Rebuild the RAG index after editing the documents |
| PII leak | A name or number format the regex doesn't know | Best-effort redaction; see limits above |
| API rate limits | Too many Groq requests | Cache plus a per-IP rate limit |

**Specific limitations:**
- One source document (`financial_docs/nordicpay.txt`, 24 facts, one chunk per fact).
- The local model is slow on CPU and its answers are not reliable yet (see below).
- No multi-turn conversation memory (stateless).
- No user authentication (demonstration only).

---

### Local model status (work in progress)

The fine-tuned TinyLlama model is the privacy option: nothing leaves the machine. It is not production-ready yet, and it is not part of the evaluation scores above.

- **Speed:** loaded with transformers in float32 it needs ~4.4 GB of RAM, so on an 8 GB laptop it swaps and takes minutes per answer. Merged with the LoRA adapter and quantized to 4-bit GGUF (636 MB, [scripts/merge_lora.py](scripts/merge_lora.py) + llama.cpp), it answers in **6-10 s** on a 2015 laptop CPU (i5-6300U), with one-fact chunks.
- **Quality:** answers are not reliable. In a smoke test it gave the Premium price for a Plus question and drifted into a `Question: ... Answer: ...` layout, which suggests the prompt format used in fine-tuning differs from the one the app sends. Next step: match the training format, then run the 34-question evaluation on it.
- The quantized model is not yet wired into the app; the app's "local" option still uses transformers.

---

## 6. What would you do for production?

- A harder evaluation set, then re-test hybrid retrieval and a reranker on it
- More documents and more fine-tuning examples (currently 15)
- Online evaluation: log latency, model and a thumbs up/down for every answer; show refusal rate, latency, feedback and cost on a stats page
- Authentication (OAuth/JWT), audit logging, HTTPS/TLS
- NER-based PII detection
- GPU inference for the local model, and streaming responses

---

## Running the solution

### Quick start (Docker)

```bash
# 1. Clone and configure
git clone https://github.com/mfafore22/nordicpay-ai.git
cd nordicpay-ai
cp .env.example .env
# Add your GROQ_API_KEY to .env

# 2. Start
docker-compose up

# 3. Open
# Frontend: http://localhost:5173
# Backend:  http://localhost:8000
```

### Manual start

```bash
# Terminal 1: backend
cd nordicpay-ai
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app.main:app --reload

# Terminal 2: frontend
cd nordicpay-ai/frontend
npm install
npm run dev
```

To use the local fine-tuned model outside Docker, set `LORA_ADAPTER_PATH=./nordic-bank-model` in `.env`. The first request loads the model into memory and takes noticeably longer.

### Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use fake retrieval and fake LLMs, so they run offline in about a second. GitHub Actions runs them on every push ([.github/workflows/tests.yml](.github/workflows/tests.yml)). They cover the API, PII redaction, rate limiting, input limits, CORS, the cache and the evaluation scoring.

### Try the API

```bash
curl http://localhost:8000/api/health

curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the monthly fee for Plus?", "model_id": "groq"}'
```

### Model selection guide

| Model | Speed | Best for |
|-------|-------|----------|
| Groq | ~0.5-2.5 seconds | Demo, daily use |
| Local LoRA | minutes (transformers, CPU) | Privacy, offline use (experimental) |
| OpenAI | 2-5 seconds | High quality (paid) |

---

## Project structure

```
nordicpay-ai/
├── app/
│   ├── main.py           # FastAPI routes and guardrails
│   ├── config.py         # Configuration and system prompt
│   ├── model_manager.py  # LLM routing
│   ├── rag_setup.py      # RAG pipeline (FAISS)
│   ├── pii.py            # Personal data redaction
│   ├── rate_limit.py     # Per-IP rate limiter
│   └── cache.py          # In-memory response cache
├── evaluation/           # 34-question offline evaluation
├── tests/                # pytest suite (runs in CI)
├── frontend/             # SvelteKit chat UI
├── financial_docs/       # Banking documents (RAG source)
├── nordic-bank-model/    # Fine-tuned LoRA adapter
├── Dockerfile
├── docker-compose.yml
└── README.md
```

---

## Requirements fulfilled

| Requirement | Implementation |
|-------------|----------------|
| Way to ask questions | SvelteKit web UI |
| LLM usage | Groq API + local fine-tuned model |
| Constrained data source | NordicPay documentation in `financial_docs/`, retrieved with RAG |
| Answer source tracking | Source passages with retrieval similarity |
| Uncertainty handling | Explicit "I don't have information" refusal, measured in the evaluation |
| Evaluation | 34-question offline evaluation with published scores |
| Testing | pytest suite in GitHub Actions |
| BONUS: Transparent pipeline | Real per-request steps shown in the UI (PII removed, passages found, model, timings) |
| BONUS: Prompts described | System prompt in `app/config.py` |
| BONUS: Easy to extend | Modular architecture, Docker support |
