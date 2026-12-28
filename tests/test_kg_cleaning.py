"""Cleaning rules — port fidelity of backend/kg_cleaning.py (Task 2, baseline numbers)."""
from kg_cleaning import (
    normalize_entity_name, refine_relations, sanitize_entity_name,
    VALID_ENTITY_TYPES, VALID_RELATION_TYPES,
)


def test_normalize_lowercases_and_collapses_whitespace():
    assert normalize_entity_name("  Wet    AMD ") == "wet age-related macular degeneration"


def test_normalize_synonym_map():
    assert normalize_entity_name("CNV") == "choroidal neovascularization"
    assert normalize_entity_name("GA") == "geographic atrophy"
    assert normalize_entity_name("OCT") == "optical coherence tomography"


def test_normalize_trailing_word_removal_only_when_long():
    # len(words) <= 2 -> trailing rule not applied (baseline behaviour)
    assert normalize_entity_name("cnv") == "choroidal neovascularization"  # synonym anyway
    assert normalize_entity_name("some cnv") == "some cnv"
    # len(words) > 2 -> trailing 'cnv'/'ga' dropped
    assert normalize_entity_name("advanced stage ga") == "advanced stage"


def test_refine_dedupes_and_skips_self_relations():
    raw = [
        {"relation_type": "cause", "entity1_type": "disease", "entity1_name": "amd",
         "entity2_type": "symptom", "entity2_name": "vision loss", "pub_id": "pub.1"},
        # exact duplicate (differently-cased) -> dropped
        {"relation_type": "cause", "entity1_type": "disease", "entity1_name": "AMD",
         "entity2_type": "symptom", "entity2_name": "Vision Loss", "pub_id": "pub.1"},
        # self-relation -> dropped
        {"relation_type": "affect", "entity1_type": "disease", "entity1_name": "amd",
         "entity2_type": "disease", "entity2_name": "AMD", "pub_id": "pub.2"},
        # empty name -> dropped
        {"relation_type": "affect", "entity1_type": "disease", "entity1_name": "",
         "entity2_type": "disease", "entity2_name": "amd", "pub_id": "pub.3"},
    ]
    out = refine_relations(raw)
    assert len(out) == 1
    assert out[0]["entity1_name"] == "age-related macular degeneration"
    assert out[0]["entity2_name"] == "vision loss"


def test_refine_resolves_entity_types_by_majority_vote():
    raw = [
        {"relation_type": "cause", "entity1_type": "disease", "entity1_name": "x",
         "entity2_type": "symptom", "entity2_name": "vision loss", "pub_id": "p1"},
        {"relation_type": "cause", "entity1_type": "treatment", "entity1_name": "x",
         "entity2_type": "symptom", "entity2_name": "vision loss", "pub_id": "p2"},
        {"relation_type": "cause", "entity1_type": "treatment", "entity1_name": "x",
         "entity2_type": "symptom", "entity2_name": "vision loss", "pub_id": "p3"},
    ]
    out = refine_relations(raw)
    assert {r["entity1_type"] for r in out} == {"treatment"}  # 2 votes vs 1


def test_majority_tie_breaks_by_type_priority():
    from kg_cleaning import get_most_frequent_type
    # disease (12) outranks treatment (10) on a 1-1 tie
    assert get_most_frequent_type({"disease": 1, "treatment": 1}) == "disease"


def test_sanitize_entity_name_local_name_form():
    assert sanitize_entity_name("anti-VEGF therapy") == "anti_VEGF_therapy"
    assert sanitize_entity_name("wet amd") == "wet_amd"
    assert sanitize_entity_name("  leading/trailing__ ") == "leading_trailing"


def test_valid_type_vocabulary_matches_baseline():
    assert len(VALID_ENTITY_TYPES) == 12
    assert len(VALID_RELATION_TYPES) == 8
    assert "risk_factor" in VALID_ENTITY_TYPES and "body_part" in VALID_ENTITY_TYPES
    assert "aggravate" in VALID_RELATION_TYPES and "prevent" in VALID_RELATION_TYPES
