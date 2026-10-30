"""Tests for RAG ingestion and retrieval with citations."""

import os
import shutil
import pytest
from core.rag.ingest import ingest_knowledge_base, split_markdown_into_chunks
from core.rag.retriever import KnowledgeRetriever, retrieve_knowledge
from core.rag.embeddings import LocalDeterministicEmbeddingsProvider

TEST_CHROMA_DIR = "./test_chroma_data"


@pytest.fixture(autouse=True)
def clean_test_chroma():
    if os.path.exists(TEST_CHROMA_DIR):
        shutil.rmtree(TEST_CHROMA_DIR, ignore_errors=True)
    yield
    if os.path.exists(TEST_CHROMA_DIR):
        shutil.rmtree(TEST_CHROMA_DIR, ignore_errors=True)


def test_markdown_chunking_structure():
    sample_md = """# Sample Title

## Section One
This is the first section explaining travel factors and fuel economy.

## Section Two
This is the second section discussing air conditioners and fans.
"""
    chunks = split_markdown_into_chunks(sample_md, "knowledge/test.md")
    assert len(chunks) == 2
    assert "Sample Title - Section One" in chunks[0]["text"]
    assert chunks[0]["metadata"]["title"] == "Sample Title"
    assert chunks[0]["metadata"]["section"] == "Section One"
    assert chunks[1]["metadata"]["section"] == "Section Two"


def test_ingestion_and_retrieval_with_citations():
    provider = LocalDeterministicEmbeddingsProvider()

    # Ingest from real knowledge directory into test Chroma store
    ingest_res = ingest_knowledge_base(
        knowledge_dir="knowledge",
        persist_dir=TEST_CHROMA_DIR,
        collection_name="test_collection",
        embeddings_provider=provider,
    )
    assert ingest_res["status"] == "success"
    assert ingest_res["files_indexed"] >= 6
    assert ingest_res["chunks_indexed"] >= 6

    # Test retrieval
    retriever = KnowledgeRetriever(
        persist_dir=TEST_CHROMA_DIR,
        collection_name="test_collection",
        embeddings_provider=provider,
    )

    results = retriever.retrieve("cooling air conditioner 24 degrees", k=2)
    assert len(results) > 0
    assert "citation" in results[0]
    assert results[0]["citation"].startswith("[source:")
    assert "text" in results[0]
    assert "metadata" in results[0]
