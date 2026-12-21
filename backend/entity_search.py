"""Entity search adapters: one BM25 interface, two implementations.

`ENTITY_SEARCH` env switch (see config.py):

  bm25_local -> BM25LocalIndex — dev/sandbox mode. A rank-bm25 index over the
               graph's entity names; mirrors what Weaviate's BM25 query does.
  weaviate   -> WeaviateEntitySearch — production mode. Talks to the Weaviate
               REST GraphQL endpoint (equivalent to the baseline's
               `collection.query.bm25(...)` call, but via HTTP so it can be
               unit-tested with a mocked transport).
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

import requests

logger = logging.getLogger(__name__)


@dataclass
class EntityHit:
    """One entity found by BM25 — `name` is the pipeline-facing display name."""
    name: str
    type: str


class EntitySearch(ABC):
    @abstractmethod
    def search(self, term: str, limit: int = 5) -> list[EntityHit]:
        """BM25 search over entity names (the baseline searches the 'Entity'
        collection with `limit=5` per expanded term)."""


class BM25LocalIndex(EntitySearch):
    """Dev-mode BM25 index over the KG's entities.

    Corpus: one document per entity, tokens = name words. This reproduces
    Weaviate BM25's behaviour closely enough that the retrieval code path
    (and its tests) is identical in both modes.
    """

    def __init__(self, entities: list[dict]):
        # entities: [{"name", "type"}, ...] — from data/kg_build/entities.json
        from rank_bm25 import BM25Okapi  # lazy: production containers don't need it
        self._entities = {e["name"]: e for e in entities}
        names = list(self._entities)
        self._corpus_tokens = {n: n.lower().split() for n in names}
        self._bm25 = BM25Okapi([self._corpus_tokens[n] for n in names])
        self._names = names

    @classmethod
    def from_artifacts(cls, entities_json: Path) -> "BM25LocalIndex":
        import json
        entities = json.loads(entities_json.read_text())
        return cls(entities)

    def search(self, term: str, limit: int = 5) -> list[EntityHit]:
        tokens = term.lower().split()
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(zip(scores, self._names), key=lambda p: -p[0])
        hits = []
        for score, name in ranked:
            if score <= 0:
                break
            hits.append(EntityHit(name=name, type=self._entities[name]["type"]))
            if len(hits) >= limit:
                break
        return hits


class WeaviateEntitySearch(EntitySearch):
    """Production-mode BM25 search over the Weaviate 'Entity' collection.

    Query ported from the baseline's rag_system.py:
        entity_collection.query.bm25(query=term, limit=5,
                                     return_properties=["name", "type"])
    issued here over the REST GraphQL endpoint so tests can mock the
    transport without a live Weaviate.
    """

    def __init__(self, http_url: str, collection: str = "Entity", timeout: float = 30.0):
        self.http_url = http_url.rstrip("/")
        self.collection = collection
        self.timeout = timeout

    def search(self, term: str, limit: int = 5) -> list[EntityHit]:
        query = (
            "{ Get { %s(bm25: { query: \"%s\" }, limit: %d) { name type } } }"
            % (self.collection, term.replace('"', '\\"'), limit)
        )
        r = requests.post(
            f"{self.http_url}/v1/graphql",
            json={"query": query},
            timeout=self.timeout,
        )
        r.raise_for_status()
        payload = r.json()
        objects = payload.get("data", {}).get("Get", {}).get(self.collection) or []
        return [EntityHit(name=o["name"], type=o["type"]) for o in objects]
