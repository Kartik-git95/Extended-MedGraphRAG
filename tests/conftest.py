"""pytest bootstrap: repo paths + shared fixtures on the REAL data.

The graph build (scripts/build_graph.py) artifacts live in data/kg_build;
session-scoped fixtures load them once for the whole test run.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from config import Settings  # noqa: E402


@pytest.fixture(scope="session")
def real_relations() -> list[dict]:
    """Cleaned relations from the shipped DeepSeek JSONs (baseline numbers)."""
    import json
    raw = []
    for rel_path in ("relations/Deepseek_V3_Relations_ct.json",
                     "relations/Deepseek_V3_Relations_pubs.json"):
        raw.extend(json.loads((REPO_ROOT / "data" / rel_path).read_text()))
    from kg_cleaning import refine_relations
    return refine_relations(raw)


@pytest.fixture(scope="session")
def kg_store(real_relations):
    """The dev-mode KG store over the full cleaned graph (rdflib + index)."""
    from kg_store import InMemoryKGStore
    return InMemoryKGStore.from_relations(real_relations, REPO_ROOT / "data/ontology/CausalAMD_ont.rdf")


@pytest.fixture(scope="session")
def bm25(real_relations):
    """The local BM25 index over the graph's entities."""
    from entity_search import BM25LocalIndex
    entities = {}
    for rel in real_relations:
        entities.setdefault(rel["entity1_name"], {"name": rel["entity1_name"], "type": rel["entity1_type"]})
        entities.setdefault(rel["entity2_name"], {"name": rel["entity2_name"], "type": rel["entity2_type"]})
    return BM25LocalIndex(list(entities.values()))


@pytest.fixture()
def mock_pipeline(bm25, kg_store):
    """Full pipeline with the deterministic mock provider."""
    from pipeline import AMDChatPipeline
    from providers import MockProvider
    return AMDChatPipeline(entity_search=bm25, kg_store=kg_store, provider=MockProvider())
