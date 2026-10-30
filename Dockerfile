# Production Dockerfile for Carbon Coach on Google Cloud Run
FROM python:3.12-slim

# Set working directory & unbuffered I/O for Google Cloud Logging
WORKDIR /app
ENV PYTHONUNBUFFERED=1
ENV PORT=8080
ENV HOST=0.0.0.0

# Install build essentials for C-extensions
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY . .

# Pre-index knowledge documents into local ChromaDB
RUN python scripts/ingest_knowledge.py

# Expose production port
EXPOSE 8080

# Run FastAPI backend with Uvicorn
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8080"]
