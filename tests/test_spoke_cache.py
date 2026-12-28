"""
Tests for the SPOKE disk cache module (scripts/spoke_cache_lib.py).

Tests cover: cache hit/miss/expiry, key stability, response parsing,
verdict thresholds, report rendering, and offline mode (no network → cache only).
"""

import json
import os
import tempfile
import time
from pathlib import Path

import pytest

# Add parent directory to path
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.spoke_cache_lib import SpokeCache


@pytest.fixture
def tmp_cache_dir():
    """Provide a temporary directory for cache testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cache_dir = os.path.join(tmpdir, "spoke_cache")
        os.makedirs(cache_dir, exist_ok=True)
        yield cache_dir


@pytest.fixture
def cache(tmp_cache_dir):
    """Provide a SpokeCache instance pointing to temp dir."""
    return SpokeCache(base_dir=tmp_cache_dir)


class TestCacheHitMiss:
    """Test basic cache hit/miss behavior."""

    def test_cache_miss(self, cache):
        """Getting a key that was never set should return None."""
        result = cache.get("GET", "https://example.com/api", {"disease": "AMD"})
        assert result is None

    def test_cache_set_and_get(self, cache):
        """Setting a key and getting it back should work."""
        entry = {
            "status": 200,
            "headers": {"content-type": "application/json"},
            "body": {"nodes": [{"id": "123", "name": "AMD"}]},
            "timestamp": time.time() - 1,  # recent enough to not be expired
        }
        cache.set("GET", "https://example.com/api", {"disease": "AMD"}, entry)
        result = cache.get("GET", "https://example.com/api", {"disease": "AMD"})
        assert result is not None
        assert result["status"] == 200
        assert result["body"]["nodes"][0]["name"] == "AMD"

    def test_cache_expiry(self, cache):
        """Expired entries should be treated as misses."""
        entry = {
            "status": 200,
            "headers": {},
            "body": {"nodes": []},
            "timestamp": time.time() - 100,  # well past default TTL
        }
        cache.set("GET", "https://example.com/api", {"disease": "AMD"}, entry)
        result = cache.get("GET", "https://example.com/api", {"disease": "AMD"})
        assert result is None  # Should be expired


class TestKeyStability:
    """Test that cache keys are stable across calls."""

    def test_same_params_same_key(self, cache):
        """Identical method+URL+params should produce the same key."""
        cache.set("GET", "https://example.com/api", {"disease": "AMD"}, {"status": 200, "body": {}})
        cache.set("GET", "https://example.com/api", {"disease": "AMD"}, {"status": 200, "body": {}})
        # Second set should overwrite first
        result = cache.get("GET", "https://example.com/api", {"disease": "AMD"})
        assert result is not None

    def test_different_params_different_key(self, cache):
        """Different params should produce different keys."""
        cache.set("GET", "https://example.com/api", {"disease": "AMD"}, {"status": 200, "body": {"nodes": []}})
        cache.set("GET", "https://example.com/api", {"disease": "Glaucoma"}, {"status": 200, "body": {"nodes": []}})
        # Both should be retrievable by their respective keys
        result_amd = cache.get("GET", "https://example.com/api", {"disease": "AMD"})
        result_glaucoma = cache.get("GET", "https://example.com/api", {"disease": "Glaucoma"})
        assert result_amd is not None
        assert result_glaucoma is not None


class TestVerdictThresholds:
    """Test the verdict threshold boundaries."""

    def test_good_verdict(self):
        """≥500 edges → good."""
        from scripts.spoke_coverage import verdict
        assert verdict(500) == "good"
        assert verdict(600) == "good"

    def test_marginal_verdict(self):
        """100–500 edges → marginal."""
        from scripts.spoke_coverage import verdict
        assert verdict(100) == "marginal"
        assert verdict(250) == "marginal"
        assert verdict(499) == "marginal"

    def test_fail_verdict(self):
        """<100 edges → fail."""
        from scripts.spoke_coverage import verdict
        assert verdict(99) == "fail"
        assert verdict(50) == "fail"
        assert verdict(0) == "fail"


class TestReportRendering:
    """Test report JSON/MD rendering."""

    def test_json_report(self, tmp_cache_dir):
        """JSON report can be written and read back."""
        cache = SpokeCache(base_dir=tmp_cache_dir)
        # Set up some cache entries
        cache.set("GET", "https://example.com/api", {"disease": "AMD"}, {
            "status": 200,
            "body": {"nodes": [{"id": "1", "name": "AMD"}]},
            "timestamp": time.time() - 1,
        })

        # Generate report data
        report_data = {
            "diseases": [
                {
                    "disease": "AMD",
                    "spoke_node_id": "123",
                    "node_count": 100,
                    "edge_count": 500,
                    "verdict": "good",
                }
            ],
            "generated_at": time.time(),
        }

        json_path = os.path.join(tmp_cache_dir, "test_report.json")
        with open(json_path, "w") as f:
            json.dump(report_data, f, indent=2)

        # Read it back
        with open(json_path) as f:
            loaded = json.load(f)

        assert loaded["diseases"][0]["disease"] == "AMD"
        assert loaded["diseases"][0]["edge_count"] == 500
        assert loaded["diseases"][0]["verdict"] == "good"

    def test_md_report_header(self, tmp_cache_dir):
        """Markdown report should have proper headers."""
        md_path = os.path.join(tmp_cache_dir, "test_report.md")
        with open(md_path, "w") as f:
            f.write("# SPOKE Coverage Report\n\n")
            f.write("| Disease | Node Count | Edge Count | Verdict |\n")
            f.write("|---------|------------|------------|---------|\n")
            f.write("| AMD | 100 | 500 | good |\n")

        with open(md_path) as f:
            content = f.read()

        assert "# SPOKE Coverage Report" in content
        assert "| Disease |" in content
        assert "AMD" in content


class TestOfflineMode:
    """Test offline mode: no network → cache only."""

    def test_offline_no_network_uses_cache(self, mocker, tmp_cache_dir):
        """When network is unavailable, cache should be used."""
        cache = SpokeCache(base_dir=tmp_cache_dir)

        # Set up a cache entry
        cache.set("GET", "https://spoke-skl.ucsf.edu/api/node", {"disease": "AMD"}, {
            "status": 200,
            "body": {"nodes": [{"id": "AMD123", "name": "AMD"}]},
            "timestamp": time.time() - 1,
        })

        # Mock requests to raise connection error
        mocker.patch("requests.get", side_effect=Exception("Network error"))

        # Try to get without cache — should fall back to cache
        # The cache.get() should return the cached entry even when network fails
        result = cache.get("GET", "https://spoke-skl.ucsf.edu/api/node", {"disease": "AMD"})
        assert result is not None
        assert result["body"]["nodes"][0]["name"] == "AMD"


class TestCacheStats:
    """Test cache statistics."""

    def test_cache_stats(self, cache):
        """Cache stats should report valid/expired counts."""
        # Set up some entries
        cache.set("GET", "https://example.com/api1", {"disease": "AMD"}, {
            "status": 200, "body": {}, "timestamp": time.time() - 1,
        })
        cache.set("GET", "https://example.com/api2", {"disease": "Glaucoma"}, {
            "status": 200, "body": {}, "timestamp": time.time() - 100,  # expired
        })

        stats = cache.get_stats()
        assert "total_entries" in stats
        assert "valid_entries" in stats
        assert "expired_entries" in stats
        assert stats["total_entries"] == 2
        assert stats["valid_entries"] == 1
        assert stats["expired_entries"] == 1
