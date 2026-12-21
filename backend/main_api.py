"""FastAPI chat + hybrid-retrieval API (the service the Vue frontend talks to).

Task 1 scope: process skeleton + health reporting.
The /api/chat and /api/hybrid-query endpoints are wired to the real pipeline
in Tasks 2 and 5; until then they answer 501 so nothing pretends to work.
"""
from __future__ import annotations

import logging
import socket
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("main_api")

app = FastAPI(title="Hybrid KG-RAG chat API", version="0.1.0")


def _tcp_reachable(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with closing(socket.create_connection((host, port), timeout=timeout)):
            return True
    except OSError:
        return False


def service_status() -> dict:
    """Live reachability of every dependency, for the health panel.

    Probes run in parallel with a short timeout: on firewalls that drop
    (not refuse) closed ports, a sequential probe chain adds seconds.
    """
    graphdb_host = settings.graphdb_url.split("//", 1)[-1].split(":")[0]
    graphdb_port = int(settings.graphdb_url.rsplit(":", 1)[-1]) if ":" in settings.graphdb_url else 7200
    ollama_host = settings.ollama_host.split("//", 1)[-1].split(":")[0]
    ollama_port = int(settings.ollama_host.rsplit(":", 1)[-1])
    with ThreadPoolExecutor(max_workers=3) as pool:
        graphdb_up, weaviate_up, ollama_up = pool.map(
            lambda t: _tcp_reachable(t[0], t[1], timeout=1.5),
            [(graphdb_host, graphdb_port),
             (settings.weaviate_host, settings.weaviate_http_port),
             (ollama_host, ollama_port)],
        )
    try:
        llm = settings.llm
        llm_up = ollama_up if llm["provider"] == "ollama" else bool(settings.groq_api_key)
        llm_error = None
    except ValueError as exc:  # e.g. groq selected without a key
        llm = {"provider": settings.llm_provider, "model": settings.llm_model}
        llm_up = False
        llm_error = str(exc)
    return {
        "graphdb": {"url": settings.graphdb_url, "up": graphdb_up},
        "weaviate": {"url": settings.weaviate_url, "up": weaviate_up, "bm25_only": True},
        "llm": {
            "provider": llm["provider"],
            "model": llm["model"],
            "up": llm_up,
            "error": llm_error,
        },
        "spoke": {"url": settings.spoke_base_url, "cache_dir": str(settings.spoke_cache_dir)},
    }


@app.get("/api/health")
def health() -> dict:
    status = service_status()
    return {
        "status": "ok",
        "time": datetime.now(timezone.utc).isoformat(),
        "services": status,
    }


@app.get("/api/chat/models")
def models() -> dict:
    llm = settings.llm
    return {"models": [llm["model"]], "default": llm["model"], "provider": llm["provider"]}


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    model: str | None = None


@app.post("/api/chat")
def chat(body: ChatRequest) -> dict:
    # Real pipeline lands in Tasks 2 (AMD chatbot) and 5 (hybrid retrieval).
    raise HTTPException(status_code=501, detail=(
        "Chat pipeline is implemented in Tasks 2/5 of the build plan; "
        "this Task-1 build only starts the services and reports health."
    ))
