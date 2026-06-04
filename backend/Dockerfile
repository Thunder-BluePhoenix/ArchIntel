# ArchIntel backend image (Phase 0).
FROM python:3.12-slim

# git is required by the ingestion cloner; build tools for native deps.
RUN apt-get update && apt-get install -y --no-install-recommends \
    git build-essential \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/archintel backend/archintel
RUN pip install --no-cache-dir -e backend

ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "archintel.main:app", "--host", "0.0.0.0", "--port", "8000"]
