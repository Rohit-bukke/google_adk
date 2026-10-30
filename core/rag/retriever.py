"""ChromaDB retriever interface with metadata citations for Carbon Coach.

RAG Guardrail: Retrieved text is used strictly for qualitative explanations and
source citations. It is never parsed for calculation values.
"""

import os
from typing import List, Dict, Any, Optional
from core.rag.embeddings import get_embeddings_provider, EmbeddingsProvider

DEFAULT_CHROMA_DIR = os.environ.get("CHROMA_DB_PATH", "./chroma_data")
DEFAULT_COLLECTION_NAME = "carbon_knowledge"


class KnowledgeRetriever:
    """Retriever for Carbon Coach knowledge documents with metadata citations."""

    def __init__(
        self,
        persist_dir: str = DEFAULT_CHROMA_DIR,
        collection_name: str = DEFAULT_COLLECTION_NAME,
        embeddings_provider: Optional[EmbeddingsProvider] = None,
    ):
        self.persist_dir = persist_dir
        self.collection_name = collection_name
        self.embeddings = embeddings_provider or get_embeddings_provider()
        self._client = None
        self._collection = None

    def _get_collection(self):
        if self._collection is None:
            import chromadb
            os.makedirs(self.persist_dir, exist_ok=True)
            self._client = chromadb.PersistentClient(path=self.persist_dir)
            self._collection = self._client.get_or_create_collection(
                name=self.collection_name,
                metadata={"description": "Carbon Coach Factor Methodology and Guidance"},
            )
        return self._collection

    def retrieve(self, query: str, k: int = 3) -> List[Dict[str, Any]]:
        """Searches the vector store and returns relevant chunks with citations."""
        collection = self._get_collection()
        
        # If collection is empty, return empty
        if collection.count() == 0:
            return []

        query_vector = self.embeddings.embed_query(query)
        results = collection.query(
            query_embeddings=[query_vector],
            n_results=min(k, collection.count()),
            include=["documents", "metadatas", "distances"],
        )

        formatted_results = []
        if results and "documents" in results and results["documents"]:
            docs = results["documents"][0]
            metadatas = results["metadatas"][0] if "metadatas" in results and results["metadatas"] else [{}] * len(docs)
            distances = results["distances"][0] if "distances" in results and results["distances"] else [0.0] * len(docs)

            for doc, meta, dist in zip(docs, metadatas, distances):
                title = meta.get("title", meta.get("source", "Knowledge Base"))
                citation = f"[source: {title}]"
                formatted_results.append({
                    "text": doc,
                    "metadata": meta,
                    "citation": citation,
                    "score": round(float(dist), 4),
                })

        return formatted_results


def retrieve_knowledge(query: str, k: int = 3, persist_dir: str = DEFAULT_CHROMA_DIR) -> Dict[str, Any]:
    """Convenience helper returning query results and assembled context."""
    retriever = KnowledgeRetriever(persist_dir=persist_dir)
    chunks = retriever.retrieve(query=query, k=k)
    citations = list({c["citation"] for c in chunks})
    
    return {
        "status": "success",
        "query": query,
        "count": len(chunks),
        "citations": citations,
        "results": chunks,
    }
