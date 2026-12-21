# Hybrid KG-RAG backend: python:3.11-slim, both APIs, spaCy model included.
# Build context is the repo root (compose sets context: ., dockerfile: backend/Dockerfile)
# so requirements.lock.txt and data/ are reachable.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# curl for the container's own wait-for-services loop
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.lock.txt /app/requirements.lock.txt
RUN pip install --no-cache-dir -r /app/requirements.lock.txt

COPY backend/ /app/backend/
COPY data/ /app/data/

ENV PYTHONPATH=/app
WORKDIR /app/backend
RUN chmod +x start.sh

EXPOSE 5555 8000
CMD ["bash", "start.sh"]
