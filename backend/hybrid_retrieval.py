"""
Merge layer: combines BM25 entity retrieval (LLMKGraph/Weaviate path from Task 2)
and SPOKE neighborhood expansion (Task 4/5.1) into one result list with source tags.

Deduplicate relations appearing in both (normalize on subject-predicate-object; keep
the LLMKG copy with provenance, mark also_in: spoke) — dedup must be
order-deterministic (sorted, per the Task 2 review lesson).

Cross-disease questions: query both backends AND all routed diseases in parallel
(threads or asyncio), merge, rank (by BM25 score for llmkgraph entries and
neighborhood proximity for spoke entries), cap totals to the existing H17 limits,
keep citation numbering stable & sorted.

Wire into pipeline.py/main_api.py: the response meta must show routed disease(s),
queried backend(s), per-backend relation counts, cache hit rate, degraded flags.
"""

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.kg_backends import KGBackend, LLMKGBackend, SpokeBackend
from backend.disease_router import DiseaseRouter


def _normalize_key(relation: Dict[str, Any]) -> Tuple[str, str, str]:
    """
    Normalize a relation on (subject, predicate, object) for deduplication.

    Returns a lowercase-stripped tuple key.
    """
    subj = relation.get("subject", "").lower().strip()
    pred = relation.get("predicate", "").lower().strip()
    obj = relation.get("object", "").lower().strip()
    return (subj, pred, obj)


def merge_results(
    llmkg_relations: List[Dict[str, Any]],
    spoke_relations: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Merge LLMKG and SPOKE relation lists, deduplicating and preserving provenance.

    - Deduplicate on (subject, predicate, object) normalized key.
    - Keep the LLMKG copy with provenance when both sources have the same relation.
    - Mark also_in: spoke for SPOKE-only relations.
    - Sort result deterministically.

    Args:
        llmkg_relations: List of relation dicts from LLMKGBackend (each with 'source': 'llmkgraph').
        spoke_relations: List of relation dicts from SpokeBackend (each with 'source': 'spoke').

    Returns:
        Dict with:
        - "relations": merged, deduplicated list sorted deterministically
        - "dedup_count": number of relations deduplicated
        - "also_in_spoke_count": number of relations marked also_in: spoke
    """
    # Build a set of LLMKG normalized keys
    llmkg_keys = set()
    for r in llmkg_relations:
        key = _normalize_key(r)
        llmkg_keys.add(key)

    # Process SPOKE relations
    merged = []
    dedup_count = 0
    also_in_spoke_count = 0

    # First add all LLMKG relations
    for r in llmkg_relations:
        merged.append(r)

    # Then process SPOKE relations
    for r in spoke_relations:
        key = _normalize_key(r)
        if key in llmkg_keys:
            # Relation appears in both — mark also_in: spoke on the LLMKG copy
            # Find the existing LLMKG copy and mark it
            for m in merged:
                if _normalize_key(m) == key:
                    if "also_in" not in m:
                        m["also_in"] = []
                    if "spoke" not in m["also_in"]:
                        m["also_in"].append("spoke")
                    dedup_count += 1
                    break
        else:
            # SPOKE-only relation — add with source tag
            r["also_in"] = "spoke"
            merged.append(r)
            also_in_spoke_count += 1

    # Sort deterministically: by source tag order (llmkgraph first), then by
    # (subject, predicate, object) key
    source_order = {"llmkgraph": 0, "spoke": 1}

    def sort_key(relation: Dict[str, Any]) -> Tuple[int, str, str, str]:
        src = relation.get("source", "unknown")
        key = _normalize_key(relation)
        return (source_order.get(src, 99), key[0], key[1], key[2])

    merged.sort(key=sort_key)

    return {
        "relations": merged,
        "dedup_count": dedup_count,
        "also_in_spoke_count": also_in_spoke_count,
    }


def _query_backend_parallel(
    backends: Dict[str, KGBackend],
    disease: str,
    limits: Optional[Tuple[int, int]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Query multiple backends in parallel using threads.

    Args:
        backends: Dict mapping disease name to KGBackend instance.
        disease: The disease name to query.
        limits: Optional (max_pairs, max_per_entity) limits.

    Returns:
        Dict mapping backend source tag to list of relations.
    """
    results = {}

    def query_one(backend_key: str, backend: KGBackend):
        try:
            rels = backend.neighbors(disease, limits)
            results[backend_key] = rels
        except Exception as e:
            results[backend_key] = []
            print(f"  WARNING: backend {backend_key} query failed: {e}")

    threads = []
    for key, backend in backends.items():
        t = threading.Thread(target=query_one, args=(key, backend))
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    return results


def retrieve(
    router: DiseaseRouter,
    backends: Dict[str, KGBackend],
    query: str,
    limits: Optional[Tuple[int, int]] = None,
) -> Dict[str, Any]:
    """
    Retrieve relations for a query using the full pipeline.

    Steps:
    1. Route the query to determine disease(s) and which backends to query.
    2. Query the selected backends (in parallel if fan-out).
    3. Merge the results with deduplication.
    4. Return a structured result with meta information.

    Args:
        router: DiseaseRouter instance for routing.
        backends: Dict mapping disease acronym to KGBackend instance.
        query: The user's question.
        limits: Optional (max_pairs, max_per_entity) — H17 caps.

    Returns:
        Dict with:
        - "relations": merged, deduplicated relation list
        - "routed_disease(s)": the disease(s) that were routed
        - "queried_backend(s)": which backends were queried
        - "per_backend_counts": dict of {source: count} per backend
        - "cache_hit_rate": overall cache hit rate (if applicable)
        - "degraded": whether any backend returned degraded responses
        - "meta": additional metadata for the response
    """
    # Step 1: Route the query
    routing = router.route(query)
    fan_out = routing.get("fan_out", False)
    queried_diseases = routing.get("queried_backends", [])

    # Map disease names to backend sources
    # If fan_out, queried_backends is a list of disease acronyms
    # If single disease, it's one acronym

    # Step 2: Determine which backends to query
    backends_to_query: Dict[str, KGBackend] = {}
    routed_diseases = []

    if fan_out:
        # Fan-out: query ALL 5 backends
        for disease_label in DISEASE_LABELS:
            if disease_label in backends:
                backends_to_query[disease_label] = backends[disease_label]
                routed_diseases.append(disease_label)
    else:
        # Single disease mode
        disease_label = routing.get("disease")
        if disease_label and disease_label in backends:
            backends_to_query[disease_label] = backends[disease_label]
            routed_diseases.append(disease_label)

    # Step 3: Query backends in parallel
    all_relations: Dict[str, List[Dict[str, Any]]] = {}
    cache_hit_rates: Dict[str, float] = {}
    degraded_flags: Dict[str, bool] = {}

    for source_tag, backend in backends_to_query.items():
        disease_for_backend = (
            routing.get("disease") if not fan_out else None
        ) or (list(backends_to_query.keys())[0] if backends_to_query else None)

        # Query the backend
        try:
            rels = backend.neighbors(
                disease_for_backend if disease_for_backend else "",
                limits,
            )
            all_relations[source_tag] = rels

            # Get health info
            health_info = backend.health()
            cache_hit_rates[source_tag] = health_info.get("cache_hit_rate", 0)
            degraded_flags[source_tag] = health_info.get("degraded", False)

        except Exception as e:
            print(f"  WARNING: backend {source_tag} query exception: {e}")
            all_relations[source_tag] = []

    # Step 4: Merge results
    # Collect all relations from all queried backends
    llmkg_relations = []
    spoke_relations = []

    for source_tag, rels in all_relations.items():
        if source_tag == "llmkgraph":
            llmkg_relations.extend(rels)
        elif source_tag == "spoke":
            spoke_relations.extend(rels)

    # Merge with deduplication
    merged = merge_results(llmkg_relations, spoke_relations)

    # Step 5: Apply H17 caps (relation limits)
    # H17: 100 pairwise / 50 per entity limits
    final_relations = merged["relations"]
    if limits:
        max_pairs, max_per_entity = limits
        # Apply pair limit
        if len(final_relations) > max_pairs:
            final_relations = final_relations[:max_pairs]
        # Apply per-entity limit (simplified: first N unique entities)
        seen_entities = set()
        entity_limited = []
        for r in final_relations:
            subj = r.get("subject", "")
            obj = r.get("object", "")
            if subj not in seen_entities:
                seen_entities.add(subj)
                entity_limited.append(r)
                if len(entity_limited) >= max_per_entity:
                    break
        final_relations = entity_limited

    # Update the dedup count
    merged["relations"] = final_relations

    # Step 6: Build the response meta
    meta = {
        "routed_disease(s)": routed_diseases,
        "queried_backend(s)": list(backends_to_query.keys()) if backends_to_query else [],
        "per_backend_relation_counts": {
            source: len(rels) for source, rels in all_relations.items()
        },
        "cache_hit_rate": {
            source: cache_hit_rates.get(source, 0) for source in backends_to_query.keys()
        },
        "degraded": any(degraded_flags.values()) if degraded_flags else False,
        "fan_out": fan_out,
        "total_relations": len(final_relations),
    }

    return {
        "relations": final_relations,
        "routed_disease(s)": routed_diseases,
        "queried_backend(s)": meta["queried_backend(s)"],
        "per_backend_counts": meta["per_backend_relation_counts"],
        "cache_hit_rate": meta["cache_hit_rate"],
        "degraded": meta["degraded"],
        "meta": meta,
    }


# Convenience: the 5 disease labels
DISEASE_LABELS = ["AMD", "Diabetic Retinopathy", "Glaucoma", "Cataract", "Retinitis Pigmentosa"]


if __name__ == "__main__":
    """Quick smoke test when run directly."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    from backend.kg_backends import LLMKGBackend, SpokeBackend
    from backend.disease_router import DiseaseRouter

    # Initialize router
    router = DiseaseRouter()

    # Initialize backends (without real connections for smoke test)
    llmkg_backend = LLMKGBackend()
    spoke_backend = SpokeBackend()

    backends = {
        "AMD": llmkg_backend,
        "Diabetic Retinopathy": llmkg_backend,
        "Glaucoma": llmkg_backend,
        "Cataract": llmkg_backend,
        "Retinitis Pigmentosa": llmkg_backend,
    }

    # Test merge function
    test_llmkg = [
        {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"},
        {"subject": "gene2", "predicate": "associated_with", "object": "Glaucoma", "source": "llmkgraph"},
    ]
    test_spoke = [
        {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "spoke"},
        {"subject": "gene3", "predicate": "related_to", "object": "RP", "source": "spoke"},
    ]

    result = merge_results(test_llmkg, test_spoke)
    print(f"Merged {len(result['relations'])} relations")
    print(f"Dedup count: {result['dedup_count']}")
    print(f"Also in spoke count: {result['also_in_spoke_count']}")
    for r in result["relations"]:
        print(f"  {r}")

    # Test routing
    test_queries = [
        "What genes are associated with AMD?",
        "How do you treat glaucoma?",
        "What are the genetic risk factors for diabetic retinopathy?",
    ]
    for q in test_queries:
        route = router.route(q)
        print(f"\nQuery: {q}")
        print(f"  Route: disease={route['disease']}, confidence={route['confidence']}, fan_out={route['fan_out']}")
