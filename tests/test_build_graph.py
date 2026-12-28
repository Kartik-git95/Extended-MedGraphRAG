"""Graph build integrity on the REAL shipped data — the Task 2 hard checks."""
import json
from pathlib import Path

from kg_cleaning import VALID_ENTITY_TYPES, VALID_RELATION_TYPES

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cleaned_relation_count_is_exactly_12245(real_relations):
    assert len(real_relations) == 12_245


def test_entity_types_exactly_12(real_relations):
    types = {r["entity1_type"] for r in real_relations} | {r["entity2_type"] for r in real_relations}
    assert len(types) == 12
    assert types == set(VALID_ENTITY_TYPES)


def test_relation_types_exactly_8(real_relations):
    types = {r["relation_type"] for r in real_relations}
    assert len(types) == 8
    assert types == set(VALID_RELATION_TYPES)


def test_every_relation_has_provenance(real_relations):
    assert all(r.get("pub_id") for r in real_relations)


def test_rdflib_graph_provenance_and_counts(kg_store):
    """The rdflib dev store must hold the same graph the baseline ships:
    12,245 RELATION nodes, each with prov:wasDerivedFrom."""
    assert kg_store.relation_count() == 12_245
    assert kg_store.provenance_coverage() == 1.0


def test_build_artifacts_exist_and_agree():
    """data/kg_build artifacts (kg.jsonl / entities.json / build_summary.json /
    kg.trig) are written and internally consistent."""
    build = REPO_ROOT / "data" / "kg_build"
    for name in ("kg.jsonl", "entities.json", "build_summary.json", "kg.trig"):
        assert (build / name).exists(), f"missing artifact {name}"

    summary = json.loads((build / "build_summary.json").read_text())
    assert summary["relation_count"] == 12_245
    assert summary["provenance_fraction"] == 1.0
    assert len(summary["entity_types"]) == 12
    assert len(summary["relation_types"]) == 8

    entities = json.loads((build / "entities.json").read_text())
    assert 7000 < len(entities) < 8000  # 7,313 on the shipped data

    lines = [json.loads(l) for l in (build / "kg.jsonl").read_text().splitlines() if l.strip()]
    assert len(lines) == 12_245
    assert all(l.get("pub_id") for l in lines)
