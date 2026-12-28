"""Relation cleaning — faithful port of the LLMKGraph baseline cleaning step.

Ported from AlexLecu/LLMKGraph backend/disambiguation/disambiguation.py
(MIT licence) so the shipped DeepSeek JSONs clean to exactly the numbers the
paper reports: 12,245 relations / 12 entity types / 8 relation types /
100% provenance. The rules are kept rule-for-rule:

  * normalize_entity_name — lowercase, whitespace collapse, trailing-word
    removal ("cnv"/"ga"), AMD synonym map
  * skip empty names and self-relations
  * de-duplicate on (relation_type, entity1_type, entity1_name,
    entity2_type, entity2_name, pub_id)
  * resolve_entity_types — majority vote per entity name, ties broken by
    the baseline's type-priority table
  * sanitize_entity_name — the GraphDB local-name form used in SPARQL

No behaviour was changed; only logging noise was trimmed.
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Iterable

logger = logging.getLogger(__name__)

# --- baseline constants --------------------------------------------------------

synonyms_map = {
    "wet amd": "wet age-related macular degeneration",
    "early amd": "early age-related macular degeneration",
    "cnv": "choroidal neovascularization",
    "amd": "age-related macular degeneration",
    "wet age-related macular degeneration amd": "wet age-related macular degeneration",
    "early age related macular degeneration amd": "early age-related macular degeneration",
    "wet armd": "wet age-related macular degeneration",
    "ga": "geographic atrophy",
    "oct": "optical coherence tomography",
    "pdt": "photodynamic therapy",
    "pcv": "polypoidal choroidal vasculopathy",
    "vma": "vitreomacular adhesion",
    "me": "macular edema",
    "namd": "neovascular age-related macular degeneration",
    "neovascular amd": "neovascular age-related macular degeneration",
}

trailing_words = {"cnv", "ga"}

VALID_ENTITY_TYPES = frozenset({
    "disease", "symptom", "treatment", "risk_factor", "test", "gene",
    "biomarker", "complication", "prognosis", "comorbidity", "progression",
    "body_part",
})
VALID_RELATION_TYPES = frozenset({
    "cause", "treat", "present", "diagnose", "aggravate", "prevent",
    "improve", "affect",
})

# --- cleaning ------------------------------------------------------------------


def get_most_frequent_type(type_counts: dict[str, int]) -> str | None:
    """Baseline tie-breaking: most frequent type, ties by type priority."""
    type_priority = {
        "disease": 12, "body_part": 11, "treatment": 10, "symptom": 9,
        "complication": 8, "comorbidity": 7, "risk_factor": 6, "biomarker": 5,
        "progression": 4, "test": 3, "gene": 2, "prognosis": 1,
    }
    if not type_counts:
        return None
    max_count = max(type_counts.values())
    candidates = [t for t, c in type_counts.items() if c == max_count]
    if len(candidates) == 1:
        return candidates[0]
    candidates.sort(key=lambda t: type_priority.get(t, 0), reverse=True)
    return candidates[0]


def resolve_entity_types(relations: list[dict]) -> list[dict]:
    """Majority vote per entity name so every mention carries one type."""
    entity_type_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for rel in relations:
        entity_type_counts[rel["entity1_name"].lower()][rel["entity1_type"]] += 1
        entity_type_counts[rel["entity2_name"].lower()][rel["entity2_type"]] += 1

    resolved: dict[str, str] = {}
    for entity, types in entity_type_counts.items():
        if len(types) > 1:
            resolved[entity] = get_most_frequent_type(dict(types))
            logger.debug("Resolved %r -> %s (votes %s)", entity, resolved[entity], dict(types))

    for rel in relations:
        for side in ("entity1", "entity2"):
            name = rel[f"{side}_name"].lower()
            if name in resolved:
                rel[f"{side}_type"] = resolved[name]
    return relations


def normalize_entity_name(name: str) -> str:
    if not isinstance(name, str):
        return ""
    name = name.lower().strip()
    name = " ".join(name.split())
    words = name.split()
    if len(words) > 2:
        while words and words[-1] in trailing_words:
            words.pop()
        name = " ".join(words)
    if name in synonyms_map:
        name = synonyms_map[name]
    return name


def refine_relations(relations: Iterable[dict]) -> list[dict]:
    """The full baseline cleaning: normalize, skip, dedupe, re-type."""
    unique: set[tuple] = set()
    refined: list[dict] = []
    for rel in relations:
        entity1_name = normalize_entity_name(rel.get("entity1_name", ""))
        entity2_name = normalize_entity_name(rel.get("entity2_name", ""))
        if not entity1_name or not entity2_name:
            logger.debug("skip empty name: %r", rel)
            continue
        if entity1_name == entity2_name:
            logger.debug("skip self-relation: %r", rel)
            continue
        key = (
            rel.get("relation_type"), rel.get("entity1_type"), entity1_name,
            rel.get("entity2_type"), entity2_name, rel.get("pub_id"),
        )
        if key in unique:
            continue
        unique.add(key)
        refined.append({
            "relation_type": rel.get("relation_type"),
            "entity1_type": rel.get("entity1_type"),
            "entity1_name": entity1_name,
            "entity2_type": rel.get("entity2_type"),
            "entity2_name": entity2_name,
            "pub_id": rel.get("pub_id"),
        })
    return resolve_entity_types(refined)


def sanitize_entity_name(name: str) -> str:
    """GraphDB local-name form (letters/digits/underscores only)."""
    replacements = {"µ": "u", "ö": "o", "é": "e"}
    for char, replacement in replacements.items():
        name = name.replace(char, replacement)
    name = re.sub(r"[\s\W]+", "_", name)
    return name.strip("_")
