"""KG runtime: loads the graph once per process and wires the pipeline.

build_graph.py writes the artifacts (data/kg_build/); this module reads them
on first use, builds the configured store + entity search + provider, and
caches the pipeline. Tests can call `rebuild()` with injected fakes.
"""
from __future__ import annotations

import logging
from pathlib import Path

from config import Settings, settings
from entity_search import BM25LocalIndex, WeaviateEntitySearch
from kg_store import InMemoryKGStore, GraphDBStore
from pipeline import AMDChatPipeline
from providers import get_provider

logger = logging.getLogger(__name__)

_pipeline: AMDChatPipeline | None = None
_build_summary: dict | None = None


def _kg_build_dir(cfg: Settings) -> Path:
    return cfg.data_dir / "kg_build"


def build_pipeline(cfg: Settings = settings) -> AMDChatPipeline:
    """Compose the pipeline from the KG_STORE / ENTITY_SEARCH / LLM_PROVIDER switches."""
    build_dir = _kg_build_dir(cfg)
    kg_jsonl = build_dir / "kg.jsonl"
    entities_json = build_dir / "entities.json"

    # --- relation store -----------------------------------------------------
    if cfg.kg_store == "graphdb":
        store = GraphDBStore(base_url=cfg.graphdb_url, repo_id=cfg.graphdb_repo)
    elif cfg.kg_store == "rdflib":
        if not kg_jsonl.exists():
            raise RuntimeError(
                f"KG artifacts missing: {kg_jsonl}. Run scripts/build_graph.py first."
            )
        store = InMemoryKGStore.from_artifacts(kg_jsonl)
    else:
        raise RuntimeError(f"KG_STORE must be 'graphdb' or 'rdflib', got {cfg.kg_store!r}")

    # --- entity search ---------------------------------------------------------
    if cfg.entity_search == "weaviate":
        search = WeaviateEntitySearch(http_url=cfg.weaviate_url)
    elif cfg.entity_search == "bm25_local":
        if not entities_json.exists():
            raise RuntimeError(
                f"Entity index missing: {entities_json}. Run scripts/build_graph.py first."
            )
        search = BM25LocalIndex.from_artifacts(entities_json)
    else:
        raise RuntimeError(
            f"ENTITY_SEARCH must be 'weaviate' or 'bm25_local', got {cfg.entity_search!r}"
        )

    provider = get_provider(
        cfg.llm_provider,
        ollama_host=cfg.ollama_host, ollama_model=cfg.llm_model,
        groq_api_key=cfg.groq_api_key, groq_model=cfg.groq_model,
        groq_base_url=cfg.groq_base_url,
    )
    return AMDChatPipeline(entity_search=search, kg_store=store, provider=provider)


def get_pipeline(cfg: Settings = settings) -> AMDChatPipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = build_pipeline(cfg)
    return _pipeline


def rebuild(cfg: Settings = settings) -> AMDChatPipeline:
    global _pipeline
    _pipeline = build_pipeline(cfg)
    return _pipeline


def load_build_summary(cfg: Settings = settings) -> dict | None:
    global _build_summary
    if _build_summary is None:
        path = _kg_build_dir(cfg) / "build_summary.json"
        if path.exists():
            import json
            _build_summary = json.loads(path.read_text())
    return _build_summary
