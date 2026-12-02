import os
from app.config import get_embedding_config, CHUNK_SIZE, CHUNK_OVERLAP, DOCUMENTS_PATH, VECTOR_STORE_PATH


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

    def retrieve(self, query, top_k=3):
        """Return the top_k chunks with a retrieval similarity in (0, 1].

        similarity = 1 / (1 + L2 distance) between the query and chunk
        embeddings. It measures how close the chunk is to the question, NOT
        how likely the generated answer is to be correct.
        """
        if not self.vector_store:
            return []
        docs = self.vector_store.similarity_search_with_score(query, k=top_k)
        return [
            {
                "text": doc.page_content,
                "similarity": round(float(1 / (1 + distance)), 3),
                "source": doc.metadata.get("source", ""),
            }
            for doc, distance in docs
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