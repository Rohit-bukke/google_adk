"""Document ingestion pipeline for Carbon Coach knowledge base.

Chunks documents, extracts titles & sections, generates embeddings,
and stores in persistent ChromaDB.
"""

import os
import re
from typing import List, Dict, Any, Optional
from core.rag.embeddings import get_embeddings_provider, EmbeddingsProvider
from core.rag.retriever import DEFAULT_CHROMA_DIR, DEFAULT_COLLECTION_NAME


def split_markdown_into_chunks(
    text: str,
    file_path: str,
    chunk_size: int = 500,
    chunk_overlap: int = 100
) -> List[Dict[str, Any]]:
    """Parses markdown document into semantic chunks with header metadata."""
    lines = text.split("\n")
    title = os.path.splitext(os.path.basename(file_path))[0].replace("_", " ").title()
    current_section = "Introduction"
    
    sections: List[Dict[str, str]] = []
    current_body: List[str] = []

    for line in lines:
        if line.startswith("# "):
            title = line[2:].strip()
            continue

        if line.startswith("## "):
            cleaned_text = "\n".join(current_body).strip()
            if cleaned_text:
                sections.append({
                    "section": current_section,
                    "text": cleaned_text,
                })
            current_body = []
            current_section = line[3:].strip()
        else:
            current_body.append(line)

    if current_body:
        sections.append({
            "section": current_section,
            "text": "\n".join(current_body).strip(),
        })

    # Chunk each section if it exceeds chunk_size
    chunks = []
    for sec in sections:
        sec_text = sec["text"]
        if not sec_text:
            continue
            
        words = sec_text.split()
        if len(words) <= chunk_size:
            chunks.append({
                "text": f"{title} - {sec['section']}:\n{sec_text}",
                "metadata": {
                    "source": os.path.basename(file_path),
                    "file_path": file_path,
                    "title": title,
                    "section": sec["section"],
                }
            })
        else:
            # Overlapping word window
            step = chunk_size - chunk_overlap
            for i in range(0, len(words), step):
                chunk_words = words[i:i + chunk_size]
                chunk_str = " ".join(chunk_words)
                chunks.append({
                    "text": f"{title} - {sec['section']} (Part {i // step + 1}):\n{chunk_str}",
                    "metadata": {
                        "source": os.path.basename(file_path),
                        "file_path": file_path,
                        "title": title,
                        "section": sec["section"],
                    }
                })

    return chunks


def ingest_knowledge_base(
    knowledge_dir: str = "knowledge",
    persist_dir: str = DEFAULT_CHROMA_DIR,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    embeddings_provider: Optional[EmbeddingsProvider] = None,
) -> Dict[str, Any]:
    """Ingests all markdown documents in knowledge_dir into ChromaDB."""
    import chromadb

    embeddings = embeddings_provider or get_embeddings_provider()
    os.makedirs(persist_dir, exist_ok=True)
    client = chromadb.PersistentClient(path=persist_dir)
    collection = client.get_or_create_collection(name=collection_name)

    if not os.path.exists(knowledge_dir):
        return {"status": "error", "message": f"Knowledge directory '{knowledge_dir}' does not exist."}

    all_chunks = []
    file_count = 0

    for root, _, files in os.walk(knowledge_dir):
        for f in files:
            if f.endswith(".md") or f.endswith(".txt"):
                file_count += 1
                full_path = os.path.join(root, f)
                with open(full_path, "r", encoding="utf-8") as doc_file:
                    content = doc_file.read()
                chunks = split_markdown_into_chunks(content, full_path)
                all_chunks.extend(chunks)

    if not all_chunks:
        return {"status": "success", "files_indexed": 0, "chunks_indexed": 0}

    # Prepare batch data for ChromaDB
    texts = [c["text"] for c in all_chunks]
    metadatas = [c["metadata"] for c in all_chunks]
    ids = [f"doc_{idx}_{c['metadata']['source']}" for idx, c in enumerate(all_chunks)]
    vectors = embeddings.embed_documents(texts)

    collection.upsert(
        ids=ids,
        documents=texts,
        metadatas=metadatas,
        embeddings=vectors,
    )

    return {
        "status": "success",
        "files_indexed": file_count,
        "chunks_indexed": len(all_chunks),
        "collection_name": collection_name,
        "persist_dir": persist_dir,
    }
