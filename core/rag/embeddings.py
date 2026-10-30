"""Embeddings provider abstraction for Carbon Coach RAG.

Supports Google Gemini Embeddings (via gemini-embedding-001) as primary,
with an interface that can be cleanly swapped for Vertex AI Vector Search
or Firestore vector search. Includes a deterministic fallback for offline/test mode.
"""

import os
import math
import hashlib
from abc import ABC, abstractmethod
from typing import List, Optional


class EmbeddingsProvider(ABC):
    """Abstract interface for text embeddings."""

    @abstractmethod
    def embed_query(self, text: str) -> List[float]:
        """Embeds a single search query string."""
        pass

    @abstractmethod
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """Embeds a batch of document texts."""
        pass


class GeminiEmbeddingsProvider(EmbeddingsProvider):
    """Google Gemini Embeddings Provider using the official google-genai SDK."""

    def __init__(self, api_key: Optional[str] = None, model: str = "gemini-embedding-001"):
        self.api_key = api_key or os.environ.get("GOOGLE_API_KEY")
        self.model = model
        if not self.api_key:
            raise ValueError("GOOGLE_API_KEY is required for GeminiEmbeddingsProvider.")

        from google import genai
        self.client = genai.Client(api_key=self.api_key)

    def embed_query(self, text: str) -> List[float]:
        resp = self.client.models.embed_content(
            model=self.model,
            contents=text,
        )
        if hasattr(resp, "embedding") and resp.embedding:
            return resp.embedding.values
        if hasattr(resp, "embeddings") and resp.embeddings:
            return resp.embeddings[0].values
        raise RuntimeError("Unexpected response structure from Gemini embed_content.")

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        resp = self.client.models.embed_content(
            model=self.model,
            contents=texts,
        )
        if hasattr(resp, "embeddings") and resp.embeddings:
            return [e.values for e in resp.embeddings]
        raise RuntimeError("Unexpected response structure from Gemini embed_content batch.")


class LocalDeterministicEmbeddingsProvider(EmbeddingsProvider):
    """Fast, deterministic fallback embeddings for offline use and unit testing.

    Generates 256-dimensional unit-normalized pseudo-embeddings from n-gram tokens.
    """

    def __init__(self, dim: int = 256):
        self.dim = dim

    def _embed_text(self, text: str) -> List[float]:
        vec = [0.0] * self.dim
        tokens = text.lower().replace("\n", " ").split()
        for token in tokens:
            h = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dim
            vec[idx] += 1.0

        # L2 normalize
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec

    def embed_query(self, text: str) -> List[float]:
        return self._embed_text(text)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_text(t) for t in texts]


def get_embeddings_provider(api_key: Optional[str] = None) -> EmbeddingsProvider:
    """Factory creating Gemini embeddings if API key is present, otherwise fallback."""
    key = api_key or os.environ.get("GOOGLE_API_KEY")
    if key and key != "your_gemini_api_key_here":
        try:
            return GeminiEmbeddingsProvider(api_key=key)
        except Exception:
            return LocalDeterministicEmbeddingsProvider()
    return LocalDeterministicEmbeddingsProvider()
