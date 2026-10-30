"""Script to ingest knowledge documents into local ChromaDB store."""

import sys
import os

# Add root directory to python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core.rag.ingest import ingest_knowledge_base


def main():
    print("Ingesting knowledge documents into ChromaDB...")
    result = ingest_knowledge_base()
    print("Ingestion Result:", result)
    if result.get("status") == "success":
        print(f"Successfully indexed {result.get('chunks_indexed')} chunks from {result.get('files_indexed')} files.")
    else:
        print("Ingestion failed:", result.get("message"))
        sys.exit(1)


if __name__ == "__main__":
    main()
