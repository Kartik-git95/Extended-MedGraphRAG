"""Flask graph-admin API: repository stats, search, ontology info over GraphDB.

Task 1 scope: health + repo listing (SPARQL wiring lands in Task 2's
scripts/build_graph.py, which this API then reports on).
"""
from __future__ import annotations

import logging

import requests
from flask import Flask, jsonify
from flask_cors import CORS

from config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("graph_api")

app = Flask(__name__)
CORS(app)  # dev convenience; the nginx proxy in compose makes it same-origin


@app.get("/api/health")
def health() -> dict:
    graphdb_up = False
    repos: list[str] = []
    error: str | None = None
    try:
        r = requests.get(f"{settings.graphdb_url}/rest/repositories", timeout=5,
                         headers={"Accept": "application/json"})
        r.raise_for_status()
        repos = [repo["id"] for repo in r.json()]
        graphdb_up = True
    except Exception as exc:  # noqa: BLE001 - report, don't crash health
        error = str(exc)
    return {
        "status": "ok" if graphdb_up else "degraded",
        "graphdb": {"url": settings.graphdb_url, "up": graphdb_up,
                    "repositories": repos, "error": error},
        "weaviate": {"url": settings.weaviate_url, "bm25_only": True},
    }


@app.get("/api/graph/repositories")
def repositories() -> dict:
    """List GraphDB repositories with their relation counts (Task 2 fills data)."""
    try:
        r = requests.get(f"{settings.graphdb_url}/rest/repositories", timeout=5,
                         headers={"Accept": "application/json"})
        r.raise_for_status()
        return {"repositories": [
            {"id": repo.get("id"), "title": repo.get("title", ""),
             "relations": None,  # counted by scripts/build_graph.py in Task 2
             } for repo in r.json()]}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc), "repositories": []}, 502
