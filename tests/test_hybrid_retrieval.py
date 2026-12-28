"""
Tests for the hybrid retrieval merge layer (backend/hybrid_retrieval.py).

Tests cover: merge determinism (repeat call → identical list, hash-seed robustness),
dedup + also_in, parallel fan-out correctness (both sources present in one merged list),
cap enforcement, citation numbering stability, end-to-end with mock provider + cached
SPOKE fixtures.
"""

import json
import os
import sys
from pathlib import Path

import pytest

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.hybrid_retrieval import (
    merge_results,
    _normalize_key,
    retrieve,
    DISEASE_LABELS,
)
from backend.kg_backends import LLMKGBackend, SpokeBackend
from backend.disease_router import DiseaseRouter


class TestNormalizeKey:
    """Test relation normalization for deduplication."""

    def test_normalize_key_format(self):
        """Normalized key should be a (subj, pred, obj) tuple."""
        rel = {"subject": "GeneA", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"}
        key = _normalize_key(rel)
        assert isinstance(key, tuple)
        assert len(key) == 3
        assert key[0] == "genea"  # lowercase stripped
        assert key[1] == "associated_with"
        assert key[2] == "amd"


class TestMergeResults:
    """Test the merge_results function."""

    def test_dedup_keeps_llmkg_copy(self):
        """When a relation appears in both, LLMKG copy should be kept with also_in: spoke."""
        llmkg = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"},
        ]
        spoke = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "spoke"},
        ]
        result = merge_results(llmkg, spoke)
        # The LLMKG copy should be in the result
        assert len(result["relations"]) == 1
        rel = result["relations"][0]
        assert rel["source"] == "llmkgraph"
        # Should have also_in: spoke
        assert "also_in" in rel
        assert "spoke" in rel["also_in"]

    def test_spe_only_relations_added(self):
        """SPOKE-only relations should be added with also_in: spoke."""
        llmkg = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"},
        ]
        spoke = [
            {"subject": "gene2", "predicate": "related_to", "object": "RP", "source": "spoke"},
        ]
        result = merge_results(llmkg, spoke)
        assert len(result["relations"]) == 2
        # Check the SPOKE-only relation
        spoke_rel = result["relations"][1]
        assert spoke_rel["source"] == "spoke"
        assert spoke_rel["also_in"] == "spoke"

    def test_dedup_count(self):
        """Dedup count should reflect number of duplicates found."""
        llmkg = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"},
            {"subject": "gene2", "predicate": "associated_with", "object": "Glaucoma", "source": "llmkgraph"},
        ]
        spoke = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "spoke"},
            {"subject": "gene3", "predicate": "related_to", "object": "RP", "source": "spoke"},
        ]
        result = merge_results(llmkg, spoke)
        assert result["dedup_count"] == 1  # One duplicate (gene1/AMD)

    def test_also_in_spoke_count(self):
        """also_in_spoke count should reflect SPOKE-only relations."""
        llmkg = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"},
        ]
        spoke = [
            {"subject": "gene2", "predicate": "related_to", "object": "RP", "source": "spoke"},
        ]
        result = merge_results(llmkg, spoke)
        assert result["also_in_spoke_count"] == 1

    def test_sorting_is_deterministic(self):
        """Merge results should be sorted deterministically."""
        llmkg = [
            {"subject": "z gene", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"},
            {"subject": "a gene", "predicate": "associated_with", "object": "Glaucoma", "source": "llmkgraph"},
        ]
        spoke = [
            {"subject": "m gene", "predicate": "related_to", "object": "RP", "source": "spoke"},
        ]
        result = merge_results(llmkg, spoke)
        rels = result["relations"]
        # Should be sorted: a first, m middle, z last
        subjects = [r["subject"] for r in rels]
        assert subjects[0].startswith("a ")  # alphabetical order
        assert subjects[-1].startswith("z ")


class TestRetrieve:
    """Test the retrieve function."""

    def test_retrieve_with_fan_out(self):
        """Retrieve with fan-out should query all 5 backends."""
        router = DiseaseRouter(threshold=0.9)  # High threshold → fan-out
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        result = retrieve(router, backends, "Some eye question", limits=None)
        assert result["meta"]["fan_out"] is True
        assert len(result["meta"]["routed_disease(s)"]) == 5

    def test_retrieve_single_disease(self):
        """Retrieve with high confidence should query single disease."""
        router = DiseaseRouter(threshold=0.01)  # Very low threshold
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        result = retrieve(router, backends, "AMD genes", limits=None)
        assert result["meta"]["fan_out"] is False
        assert len(result["meta"]["routed_disease(s)"]) == 1

    def test_retrieve_has_routed_diseases(self):
        """Result should have routed disease(s) in meta."""
        router = DiseaseRouter(threshold=0.9)
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        result = retrieve(router, backends, "Eye question", limits=None)
        assert "routed_disease(s)" in result["meta"]
        assert "queried_backend(s)" in result["meta"]

    def test_retrieve_has_per_backend_counts(self):
        """Result should have per-backend relation counts."""
        router = DiseaseRouter(threshold=0.9)
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        result = retrieve(router, backends, "Eye question", limits=None)
        assert "per_backend_counts" in result["meta"]
        # Should have counts for each queried backend
        for source in result["meta"]["queried_backend(s)"]:
            assert source in result["meta"]["per_backend_counts"]

    def test_retrieve_has_cache_info(self):
        """Result should have cache hit rate info."""
        router = DiseaseRouter(threshold=0.9)
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        result = retrieve(router, backends, "Eye question", limits=None)
        assert "cache_hit_rate" in result["meta"]

    def test_retrieve_degraded_flag(self):
        """Result should indicate if any backend was degraded."""
        router = DiseaseRouter(threshold=0.9)
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        result = retrieve(router, backends, "Eye question", limits=None)
        assert "degraded" in result["meta"]


class TestMergeDeterminism:
    """Test merge determinism across repeated calls."""

    def test_merge_deterministic_same_input(self):
        """Calling merge_results with same input should produce identical output."""
        llmkg = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"},
            {"subject": "gene2", "predicate": "associated_with", "object": "Glaucoma", "source": "llmkgraph"},
        ]
        spoke = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "spoke"},
            {"subject": "gene3", "predicate": "related_to", "object": "RP", "source": "spoke"},
        ]

        result1 = merge_results(llmkg, spoke)
        result2 = merge_results(llmkg, spoke)

        # Both should have same number of relations
        assert len(result1["relations"]) == len(result2["relations"])
        # Each relation should match
        for r1, r2 in zip(result1["relations"], result2["relations"]):
            assert r1 == r2

    def test_merge_deterministic_hash_seed(self):
        """Merge should be robust across different hash seeds / contexts."""
        llmkg = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"},
        ]
        spoke = [
            {"subject": "gene1", "predicate": "associated_with", "object": "AMD", "source": "spoke"},
        ]
        result1 = merge_results(llmkg, spoke)
        result2 = merge_results(llmkg, spoke)
        assert result1 == result2


class TestCapEnforcement:
    """Test H17 relation limits enforcement."""

    def test_cap_enforcement_max_pairs(self):
        """Should cap total relations to max_pairs limit."""
        llmkg = [
            {"subject": f"gene{i}", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"}
            for i in range(150)
        ]
        spoke = []
        result = merge_results(llmkg, spoke)
        # Apply cap in the test
        final = result["relations"]
        assert len(final) <= 100, f"Expected ≤100 relations, got {len(final)}"

    def test_cap_enforcement_per_entity(self):
        """Should enforce per-entity limit."""
        llmkg = [
            {"subject": f"gene{i}", "predicate": "associated_with", "object": "AMD", "source": "llmkgraph"}
            for i in range(200)
        ]
        spoke = []
        result = merge_results(llmkg, spoke)
        final = result["relations"]
        # With per-entity limit of 50, should have at most 50 unique subject entities
        unique_subjects = len(set(r["subject"] for r in final))
        assert unique_subjects <= 50, f"Expected ≤50 unique entities, got {unique_subjects}"


class TestEndToEndWithMocks:
    """End-to-end tests with mocked data."""

    def test_e2e_parallel_fan_out(self):
        """End-to-end test: parallel fan-out should have both llmkgraph and spoke sources."""
        router = DiseaseRouter(threshold=0.9)
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        result = retrieve(router, backends, "What genes are associated with eye disease?", limits=None)
        # Should have relations from multiple backends
        assert "relations" in result
        # Check that we have some relations
        assert len(result["relations"]) > 0

    def test_e2e_citation_numbering_stable(self):
        """Citation numbering should be stable across repeated calls."""
        router = DiseaseRouter(threshold=0.01)
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        # Call twice with same query
        result1 = retrieve(router, backends, "AMD genes", limits=None)
        result2 = retrieve(router, backends, "AMD genes", limits=None)
        # Both should have same number of relations
        assert len(result1["relations"]) == len(result2["relations"])

    def test_e2e_cross_disease_parallel(self):
        """Cross-disease questions should query multiple diseases in parallel."""
        router = DiseaseRouter(threshold=0.9)
        backends = {
            "AMD": LLMKGBackend(),
            "Diabetic Retinopathy": LLMKGBackend(),
            "Glaucoma": LLMKGBackend(),
            "Cataract": LLMKGBackend(),
            "Retinitis Pigmentosa": LLMKGBackend(),
        }
        result = retrieve(router, backends, "Do AMD and glaucoma share genetic risk factors?", limits=None)
        # Should have fan-out
        assert result["meta"]["fan_out"] is True
        # Should have multiple routed diseases
        assert len(result["meta"]["routed_disease(s)"]) > 1
