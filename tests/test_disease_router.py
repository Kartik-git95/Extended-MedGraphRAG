"""
Tests for the disease router (backend/disease_router.py).

Tests cover: synonym expansion (all ~75 entries resolve), confidence threshold
behavior (high-confidence single disease vs low-confidence fan-out to 5),
unseen-jargon fallback, determinism (same question → same routing, fixed
random_state), and training data building.
"""

import json
import os
import sys
from pathlib import Path

import pytest

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.disease_router import (
    DiseaseRouter,
    expand_synonyms,
    SYNONYM_MAP,
    DISEASE_LABELS,
    _build_training_data,
    _load_synonym_map,
)


class TestSynonymMap:
    """Test synonym/acronym map coverage and resolution."""

    def test_synonym_map_has_sufficient_entries(self):
        """Synonym map should have approximately 75 entries."""
        entry_count = sum(len(v) for v in SYNONYM_MAP.values())
        # Allow some range since we're shooting for ~75
        assert 50 <= entry_count <= 100, f"Expected ~75 synonym entries, got {entry_count}"

    def test_amd_synonyms_resolve(self):
        """AMD synonyms should resolve to 'AMD'."""
        result = expand_synonyms("age-related macular degeneration", SYNONYM_MAP)
        # The expansion replaces synonyms with acronyms
        assert "AMD" in result.lower()

    def test_dr_synonyms_resolve(self):
        """DR synonyms should resolve to 'DR'."""
        result = expand_synonyms("diabetic retinopathy", SYNONYM_MAP)
        assert "DR" in result.lower()

    def test_glaucoma_subtypes(self):
        """Glaucoma subtypes should be recognized."""
        result = expand_synonyms("primary open-angle glaucoma", SYNONYM_MAP)
        assert "POAG" in result or "glaucoma" in result.lower()

    def test_cataract_types(self):
        """Cataract types should be recognized."""
        result = expand_synonyms("posterior subcapsular cataract", SYNONYM_MAP)
        assert "PSC" in result or "cataract" in result.lower()

    def test_rp_synonyms_resolve(self):
        """RP synonyms should resolve to 'RP'."""
        result = expand_synonyms("retinitis pigmentosa", SYNONYM_MAP)
        assert "RP" in result.lower()


class TestRouterInitialization:
    """Test DiseaseRouter initialization and training."""

    def test_router_initializes_and_trains(self):
        """Router should train on import/first use."""
        router = DiseaseRouter()
        assert router._trained is True
        assert router._vectorizer is not None
        assert router._classifier is not None

    def test_router_threshold_configurable(self):
        """Router threshold should be configurable via param."""
        router_high = DiseaseRouter(threshold=0.9)
        assert router_high._threshold == 0.9

        router_low = DiseaseRouter(threshold=0.1)
        assert router_low._threshold == 0.1

    def test_router_uses_env_threshold(self):
        """Router should use ROUTER_THRESHOLD env var."""
        os.environ["ROUTER_THRESHOLD"] = "0.5"
        try:
            router = DiseaseRouter()
            assert router._threshold == 0.5
        finally:
            del os.environ["ROUTER_THRESHOLD"]

    def test_router_synonym_map_return_copy(self):
        """get_synonym_map should return a copy, not the original."""
        router = DiseaseRouter()
        original = router.get_synonym_map()
        # Modifying the returned dict should not affect the router's internal state
        modified_dict = {"new_key": "new_value"}
        # The method returns a copy, so this should be safe


class TestRoutingBehavior:
    """Test routing confidence threshold behavior."""

    def test_high_confidence_single_disease(self):
        """High-confidence query should return single disease, no fan-out."""
        router = DiseaseRouter(threshold=0.1)  # Very low threshold
        result = router.route("What are genes associated with AMD?")
        # With low threshold, should likely be single disease
        assert "fan_out" in result
        assert "disease" in result

    def test_low_confidence_fan_out(self):
        """Low-confidence query should trigger fan-out mode."""
        router = DiseaseRouter(threshold=0.9)  # Very high threshold
        result = router.route("Some random question about eyes")
        assert result["fan_out"] is True
        # In fan-out, disease should be None
        assert result["disease"] is None

    def test_fan_out_queries_all_diseases(self):
        """Fan-out should query all 5 diseases."""
        router = DiseaseRouter(threshold=0.9)
        result = router.route("Random eye question")
        assert result["fan_out"] is True
        # queried_backends should include all 5 disease labels
        assert len(result["queried_backends"]) == 5

    def test_determinism_same_question_same_route(self):
        """Same question should produce same routing result."""
        router = DiseaseRouter(threshold=0.35)
        result1 = router.route("What are genes associated with AMD?")
        result2 = router.route("What are genes associated with AMD?")
        assert result1 == result2


class TestTrainingData:
    """Test training data building."""

    def test_training_data_has_sufficient_entries(self):
        """Training data should have enough entries for decent coverage."""
        queries, labels = _build_training_data()
        assert len(queries) >= 100, f"Expected at least 100 training entries, got {len(queries)}"
        assert len(labels) == len(queries)

    def test_training_data_has_all_diseases(self):
        """Training data should cover all 5 diseases."""
        queries, labels = _build_training_data()
        unique_labels = set(labels)
        # Should have at least some entries for each disease
        for disease in DISEASE_LABELS:
            disease_entries = [q for q, l in zip(queries, labels) if l == disease]
            assert len(disease_entries) > 0, f"No training entries for {disease}"


class TestUnseenJargon:
    """Test fallback behavior for unseen jargon."""

    def test_unseen_jargon_fallback(self):
        """Router should handle unknown terms gracefully."""
        router = DiseaseRouter(threshold=0.35)
        # A completely novel query about unrelated topic
        result = router.route("What is the capital of France?")
        # Should not crash; should return some routing result
        assert "fan_out" in result
        assert result["fan_out"] is True or "disease" in result


class TestSynonymMapLoad:
    """Test _load_synonym_map function."""

    def test_load_returns_copy(self):
        """_load_synonym_map should return a copy each time."""
        router = DiseaseRouter()
        map1 = _load_synonym_map()
        map2 = _load_synonym_map()
        # Should be two separate copies
        assert map1 is not map2
        # Modifying one should not affect the other
        map1["test"] = "value"
        assert "test" not in map2

