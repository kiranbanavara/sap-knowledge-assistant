FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
RUN pip install --no-cache-dir -e ".[chroma]"

COPY src/ ./src/
COPY scripts/ ./scripts/
COPY data/sample_docs/ ./data/sample_docs/

RUN mkdir -p /app/data/chroma_db

EXPOSE 8000

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
