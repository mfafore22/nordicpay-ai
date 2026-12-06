import os 
from dotenv import load_dotenv

load_dotenv()


# LLM API keys
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
GROK_API_KEY = os.getenv("GROK_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# Groq retires models over time; change this in .env without touching code.
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")


# Embedding config
EMBEDDING_BACKEND = os.getenv("EMBEDDING_BACKEND", "huggingface")  
HUGGINGFACE_MODEL_SIZE = os.getenv("HUGGINGFACE_MODEL", "small")


HUGGINGFACE_MODELS = {
    "small": "sentence-transformers/all-MiniLM-L6-v2",
    "medium": "sentence-transformers/all-mpnet-base-v2",
    "large": "sentence-transformers/all-mpnet-large-v2",
}

OPENAI_EMBEDDING_MODEL = {
    "small": "text-embedding-3-small",
    "medium": "text-embedding-3-medium",
    "large": "text-embedding-3-large",
}

OPENAI_EMBEDDING_MODELS = os.getenv("OPENAI_EMBEDDING_MODEL", "small")


#Local model config
BASE_MODEL_ID = os.getenv("BASE_MODEL_ID", "TinyLlama/TinyLlama-1.1B-Chat-v1.0")
LORA_ADAPTER_PATH = os.getenv("LORA_ADAPTER_PATH", "./nordic-bank-model")

# RAG config
DOCUMENTS_PATH = "./financial_docs"
VECTOR_STORE_PATH = "./faiss_index"
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "200"))
# How chunks are ranked: "faiss" (meaning), "bm25" (keywords) or "hybrid" (both, fused by rank)
RETRIEVAL_MODE = os.getenv("RETRIEVAL_MODE", "faiss")

# Generation config
MAX_TOKENS = 512
# 0 = deterministic (greedy) decoding. A banking assistant should give the same
# answer to the same question, and evaluation scores must be reproducible.
TEMPERATURE = 0.0

# Cache (in-memory only, never written to disk)
CACHE_TTL = 3600

# Security / abuse limits
# Comma-separated list of origins allowed to call the API from a browser.
ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o.strip()
]
MAX_QUESTION_LENGTH = int(os.getenv("MAX_QUESTION_LENGTH", "500"))
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "20"))

# Exact refusal sentence the model is told to use (also used by the evaluation)
REFUSAL_TEXT = "I don't have information about that."

# System prompt used for all models
SYSTEM_PROMPT = """You are NordicPay banking assistant. Answer customer questions accurately and concisely based ONLY on the provided context. If the context doesn't contain the answer, say "I don't have information about that." Some personal details in the question may be replaced with placeholders such as [EMAIL] or [IBAN]; never ask the customer to repeat them. Be professional and helpful."""


def get_available_models():
    """Return list of available model backends based on which API keys are set"""
    models = []
    
    if OPENAI_API_KEY and not OPENAI_API_KEY.startswith("sk-your"):
        models.append({
            "id": "openai",
            "name": "OpenAI GPT-4o-mini",
            "type": "api",
            "ready": True
        })
    
    if GROQ_API_KEY:
        models.append({
            "id": "groq",
            "name": f"Groq {GROQ_MODEL.split('/')[-1]}",
            "type": "api", 
            "ready": True
        })
    
    if os.path.exists(LORA_ADAPTER_PATH):
        models.append({
            "id": "local-lora",
            "name": "NordicPay Fine-tuned (Local)",
            "type": "local",
            "ready": True
        })
    
    return models

def get_embedding_config():
    if EMBEDDING_BACKEND == "openai":
        if not OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY not set")
        return {
            "backend": "openai",
            "model": OPENAI_EMBEDDING_MODEL.get(OPENAI_EMBEDDING_MODELS, "text-embedding-3-small"),
            "api_key": OPENAI_API_KEY
        }
    return {
        "backend": "huggingface",
        "model": HUGGINGFACE_MODELS.get(HUGGINGFACE_MODEL_SIZE, HUGGINGFACE_MODELS["small"])
    }