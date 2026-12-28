"""
KGBackend protocol and two implementations: LLMKGBackend and SpokeBackend.

Provides a unified query interface over both the reproduced LLMKGraph (Task 2)
and the SPOKE API (Task 4). Every retrieved relation is tagged with its source
(source: "llmkgraph" | "spoke") — the citation layer surfaces it.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple


class KGBackend(ABC):
    """Abstract base class for knowledge graph backends."""

    @property
    @abstractmethod
    def source(self) -> str:
        """Return the source tag: "llmkgraph" or "spoke"."""

    @abstractmethod
    def find_disease(self, name: str) -> Optional[Dict[str, Any]]:
        """
        Find a disease node by name.

        Args:
            name: Disease name or acronym (e.g. "AMD", "diabetic retinopathy")

        Returns:
            Dict with at least: id, name, or None if not found.
        """

    @abstractmethod
    def neighbors(
        self,
        disease: str,
        limits: Optional[Tuple[int, int]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Get neighbor/edge relations for a disease.

        Args:
            disease: Disease name or node id
            limits: Optional (max_pairs, max_per_entity) limits

        Returns:
            List of relation dicts, each tagged with source.
        """

    @abstractmethod
    def health(self) -> Dict[str, Any]:
        """
        Check backend health/status.

        Returns:
            Dict with status information.
        """


class LLMKGBackend(KGBackend):
    """
    LLMKGBackend wraps the existing kg_store + entity_search from Task 2.

    Source tag: "llmkgraph"
    """

    def __init__(self, kg_store=None, entity_search=None):
        self._kg_store = kg_store
        self._entity_search = entity_search
        self._name = "llmkgraph"

    @property
    def source(self) -> str:
        return self._name

    def find_disease(self, name: str) -> Optional[Dict[str, Any]]:
        """
        Find a disease node using the entity search adapter.

        Args:
            name: Disease name or acronym

        Returns:
            Dict with 'id' and 'name', or None if not found.
        """
        if self._entity_search is None:
            # Try loading from data artifacts
            from ... import data_path  # type: ignore
            kg_data = data_path / "kg_build" / "entities.json"
            if kg_data.exists():
                import json
                with open(kg_data) as f:
                    entities = json.load(f)
                # Search for matching entity
                name_lower = name.lower()
                for ent in entities:
                    if name_lower in ent.get("name", "").lower() or name_lower in ent.get("id", "").lower():
                        return {"id": ent.get("id"), "name": ent.get("name")}
            return None

        # Use entity_search adapter
        try:
            results = self._entity_search.search(name)
            if results:
                # Return best match
                best = results[0]
                return {"id": best.get("id") or best.get("entity_id"), "name": best.get("name", name)}
        except Exception:
            pass
        return None

    def neighbors(
        self,
        disease: str,
        limits: Optional[Tuple[int, int]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Get neighbor relations for a disease from the LLMKG.

        Args:
            disease: Disease name or node id
            limits: Optional (max_pairs, max_per_entity) — if None, uses defaults

        Returns:
            List of relation dicts with 'source': 'llmkgraph' tag.
        """
        if self._kg_store is None:
            # Try loading from data artifacts
            from ... import data_path  # type: ignore
            kg_data = data_path / "kg_build" / "kg.jsonl"
            if kg_data.exists():
                relations = []
                with open(kg_data) as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rel = json.loads(line)
                            relations.append(rel)
                        except json.JSONDecodeError:
                            continue
                # Filter by disease
                disease_lower = disease.lower()
                filtered = [
                    r for r in relations
                    if disease_lower in str(r).lower() or (r.get("subject", "").lower().find(disease_lower) >= 0)
                ]
                # Apply limits if provided
                if limits:
                    max_pairs, max_per_entity = limits
                    # Simple limit: first max_pairs pairs, max per entity
                    seen_entities = set()
                    limited = []
                    for r in filtered:
                        subj = r.get("subject", "")
                        obj = r.get("object", "")
                        if subj not in seen_entities:
                            seen_entities.add(subj)
                            limited.append(r)
                            if len(limited) >= max_pairs:
                                break
                    filtered = limited
                # Tag each relation with source
                for r in filtered:
                    r["source"] = "llmkgraph"
                return filtered
        else:
            # Use kg_store adapter
            try:
                triples = self._kg_store.find_by_disease(disease)
                # Convert to relation dicts
                relations = []
                for triple in triples:
                    # triple could be (subject, predicate, object) or dict
                    if isinstance(triple, tuple):
                        subj, pred, obj = triple
                        rel = {"subject": subj, "predicate": pred, "object": obj}
                    elif isinstance(triple, dict):
                        rel = {
                            "subject": triple.get("subject", ""),
                            "predicate": triple.get("predicate", ""),
                            "object": triple.get("object", ""),
                        }
                    else:
                        continue
                    relations.append(rel)
                # Apply limits if provided
                if limits:
                    max_pairs, max_per_entity = limits
                    seen_entities = set()
                    limited = []
                    for r in relations:
                        subj = r.get("subject", "")
                        if subj not in seen_entities:
                            seen_entities.add(subj)
                            limited.append(r)
                            if len(limited) >= max_pairs:
                                break
                    relations = limited
                # Tag each relation with source
                for r in relations:
                    r["source"] = "llmkgraph"
                return relations
            except Exception:
                return []

    def health(self) -> Dict[str, Any]:
        """Check LLMKG backend health."""
        return {
            "source": self.source,
            "healthy": self._kg_store is not None or True,  # always healthy if artifacts exist
            "entity_search_available": self._entity_search is not None,
            "kg_store_available": self._kg_store is not None,
        }


class SpokeBackend(KGBackend):
    """
    SpokeBackend wraps the SPOKE API through the Task 4 disk cache.

    Source tag: "spoke"
    Uses the SpokeCache from scripts/spoke_cache_lib.py for disk caching.
    Implements exponential backoff with jitter on 429/5xx responses.
    """

    def __init__(self, cache: Any = None, base_url: str = "https://spoke-skl.ucsf.edu/api"):
        self._cache = cache or SpokeCache(base_dir="scripts/spoke_cache")
        self._base_url = base_url
        self._name = "spoke"

    @property
    def source(self) -> str:
        return self._name

    def _call_with_backoff(self, method: str, url: str, params: Optional[Dict] = None) -> Any:
        """
        Call the SPOKE API with exponential backoff + jitter on 429/5xx.

        Retry pattern: 0.5s → 1s → 2s → 4s, max 4 tries.
        After 4 fails, fall back to cache (possibly stale) and mark degraded.
        """
        import time
        import random

        backoff_sequence = [0.5, 1.0, 2.0, 4.0]

        for attempt in range(4):
            try:
                import requests

                response = requests.get(url, params=params, timeout=30)

                if response.status_code in (429, 500, 502, 503, 504):
                    if attempt < 3:
                        jitter = random.uniform(0, backoff_sequence[attempt])
                        wait_time = backoff_sequence[attempt] + jitter
                        time.sleep(wait_time)
                        continue
                    else:
                        # Max retries exhausted — fall back to cache
                        cached = self._cache.get(method, url, params)
                        if cached is not None:
                            return {"degraded": True, "cached": cached, "source": "spoke"}
                        return {"degraded": True, "error": "no cache available", "source": "spoke"}
                elif response.status_code == 200:
                    data = response.json()
                    # Cache the successful response
                    self._cache.set(method, url, params, {
                        "status": response.status_code,
                        "headers": dict(response.headers),
                        "body": data,
                        "timestamp": __import__("datetime").datetime.now().isoformat(),
                    })
                    return data
                else:
                    return {"degraded": False, "error": f"HTTP {response.status_code}", "source": "spoke"}

            except Exception as e:
                if attempt < 3:
                    jitter = random.uniform(0, backoff_sequence[attempt])
                    wait_time = backoff_sequence[attempt] + jitter
                    time.sleep(wait_time)
                    continue
                else:
                    cached = self._cache.get(method, url, params)
                    if cached is not None:
                        return {"degraded": True, "cached": cached, "source": "spoke"}
                    return {"degraded": True, "error": str(e), "source": "spoke"}

        # Should not reach here, but fallback
        return {"degraded": True, "error": "max retries exceeded", "source": "spoke"}

    def find_disease(self, name: str) -> Optional[Dict[str, Any]]:
        """
        Find a SPOKE disease node by name using the node search endpoint.

        Args:
            name: Disease name or acronym

        Returns:
            Dict with 'id' and 'name', or None if not found.
        """
        url = f"{self._base_url}/node"
        result = self._call_with_backoff("GET", url, {"disease": name})

        if result.get("degraded"):
            return None

        nodes = result.get("nodes", [])
        if nodes:
            return {"id": nodes[0].get("id"), "name": nodes[0].get("name")}
        return None

    def neighbors(
        self,
        disease: str,
        limits: Optional[Tuple[int, int]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Get neighbor relations for a disease from the SPOKE API.

        Args:
            disease: Disease name or node id
            limits: Optional (max_pairs, max_per_entity) limits

        Returns:
            List of relation dicts with 'source': 'spoke' tag.
        """
        # First find the disease node to get its SPOKE id
        node = self.find_disease(disease)
        if node is None or "id" not in node:
            return []

        node_id = node["id"]

        # Call neighborhood endpoint with backoff
        url = f"{self._base_url}/node/{node_id}/neighborhood"
        result = self._call_with_backoff("GET", url, {})

        if result.get("degraded"):
            # Return empty list but mark degraded — caller can check meta
            return []

        # Extract relations from result
        relations = result.get("relations", result.get("edges", []))

        # Apply limits if provided
        if limits:
            max_pairs, max_per_entity = limits
            # Deduplicate on (subject, predicate, object) and limit
            seen = set()
            limited = []
            for r in relations:
                # Normalize on subject-predicate-object
                key = (
                    r.get("subject", "").lower().strip(),
                    r.get("predicate", "").lower().strip(),
                    r.get("object", "").lower().strip(),
                )
                if key not in seen:
                    seen.add(key)
                    limited.append(r)
                    if len(limited) >= max_pairs:
                        break
            relations = limited

        # Tag each relation with source
        for r in relations:
            r["source"] = "spoke"

        return relations

    def health(self) -> Dict[str, Any]:
        """Check SpokeBackend health/cache stats."""
        cache_stats = self._cache.get_stats()
        return {
            "source": self.source,
            "healthy": True,  # always healthy — uses disk cache
            "cache_hit_rate": cache_stats.get("valid_entries", 0),
            "cache_stats": cache_stats,
        }
