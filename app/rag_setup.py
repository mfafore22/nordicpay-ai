import os
from app.config import (
    get_embedding_config, CHUNK_SIZE, CHUNK_OVERLAP, DOCUMENTS_PATH, VECTOR_STORE_PATH, RETRIEVAL_MODE,
)

RETRIEVAL_MODES = ("faiss", "bm25", "hybrid")


class RAGPipeline:
    def __init__(self):
        # Heavy imports are done here, not at module level, so the API and its
        # tests can be imported without torch / sentence-transformers installed.
        from langchain_community.embeddings import HuggingFaceEmbeddings

        embedding_config = get_embedding_config()

        if embedding_config["backend"] == "openai":
            from langchain_openai import OpenAIEmbeddings
            self.embeddings = OpenAIEmbeddings(
                model=embedding_config["model"],
                openai_api_key=embedding_config["api_key"]
            )
        else:
            self.embeddings = HuggingFaceEmbeddings(
                model_name=embedding_config["model"]
            )

        self.vector_store = None
        self._load_or_build()
        self._build_keyword_index()

    def _load_or_build(self):
        from langchain_community.vectorstores import FAISS

        if os.path.exists(VECTOR_STORE_PATH):
            print(f"Loading existing vector store from {VECTOR_STORE_PATH}")
            self.vector_store = FAISS.load_local(
                VECTOR_STORE_PATH, self.embeddings, allow_dangerous_deserialization=True
            )
            print(f"Vector store loaded.")
        else:
            print("No vector store found. Building...")
            self.build()

    def build(self):
        from langchain_community.document_loaders import DirectoryLoader, TextLoader
        from langchain_community.vectorstores import FAISS
        from langchain_core.documents import Document

        from app.chunking import split_into_facts

        if not os.path.exists(DOCUMENTS_PATH):
            os.makedirs(DOCUMENTS_PATH)
            print(f"Created {DOCUMENTS_PATH} — add your .txt files there and restart.")
            return

        loader = DirectoryLoader(
            DOCUMENTS_PATH, glob="**/*.txt", loader_cls=TextLoader,
            loader_kwargs={"encoding": "utf-8"},
        )
        documents = loader.load()

        if not documents:
            print("No documents found.")
            return

        print(f"Loaded {len(documents)} documents")

        # One chunk per fact (paragraph); see app/chunking.py.
        chunks = [
            Document(page_content=fact, metadata=doc.metadata)
            for doc in documents
            for fact in split_into_facts(doc.page_content, CHUNK_SIZE, CHUNK_OVERLAP)
        ]
        print(f"Split into {len(chunks)} chunks")

        self.vector_store = FAISS.from_documents(chunks, self.embeddings)
        self.vector_store.save_local(VECTOR_STORE_PATH)
        print(f"Vector store saved to {VECTOR_STORE_PATH}")
        self._build_keyword_index()

    def _build_keyword_index(self):
        """BM25 index over the same chunks FAISS holds (same order as self.chunks)."""
        from app.hybrid import BM25Index

        self.chunks = list(self.vector_store.docstore._dict.values()) if self.vector_store else []
        self.bm25 = BM25Index([c.page_content for c in self.chunks])

    def retrieve(self, query, top_k=3, mode=None):
        """Return the top_k chunks, ranked by FAISS, BM25 or both (hybrid).

        Each result carries a retrieval similarity in (0, 1]:
        1 / (1 + L2 distance) between the query and chunk embeddings, also in
        bm25/hybrid mode. It measures how close the chunk is to the question,
        NOT how likely the generated answer is to be correct.
        """
        from app.hybrid import reciprocal_rank_fusion

        mode = mode or RETRIEVAL_MODE
        if mode not in RETRIEVAL_MODES:
            raise ValueError(f"Unknown retrieval mode: {mode}")
        if not self.vector_store or not self.chunks:
            return []

        # The corpus is small, so score every chunk with FAISS (cheap) and
        # keep the similarity for display whatever ranking is used.
        by_text = {c.page_content: i for i, c in enumerate(self.chunks)}
        hits = self.vector_store.similarity_search_with_score(query, k=len(self.chunks))
        faiss_rank, similarity = [], {}
        for doc, distance in hits:
            i = by_text[doc.page_content]
            faiss_rank.append(i)
            similarity[i] = round(float(1 / (1 + distance)), 3)

        if mode == "faiss":
            order = faiss_rank
        elif mode == "bm25":
            order = self.bm25.ranked(query)
        else:
            order = reciprocal_rank_fusion([faiss_rank, self.bm25.ranked(query)])

        return [
            {
                "text": self.chunks[i].page_content,
                "similarity": similarity.get(i, 0.0),
                "source": self.chunks[i].metadata.get("source", ""),
            }
            for i in order[:top_k]
        ]

    def get_context(self, query, top_k=3):
        docs = self.retrieve(query, top_k)
        if not docs:
            return ""
        return "\n".join([d["text"] for d in docs])

    def doc_count(self):
        if not self.vector_store:
            return 0
        return self.vector_store.index.ntotal