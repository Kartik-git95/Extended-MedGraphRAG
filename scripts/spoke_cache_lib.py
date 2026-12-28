"""
SPOKE API disk cache module.

Provides:
- stable hashing of (method + URL + params) for cache keys
- read/write cache entries to disk under a base directory
- TTL-based expiry support
- offline mode: when no network is available, serves from cache only
"""

import hashlib
import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional


def _hash_key(method: str, url: str, params: Optional[Dict] = None) -> str:
    """Generate a stable hash key from method, URL, and params."""
    composite = f"{method}:{url}"
    if params:
        # Sort params for deterministic ordering
        sorted_params = sorted(params.items()) if isinstance(params, dict) else params
        composite += ":" + json.dumps(sorted_params, sort_keys=True)
    return hashlib.sha256(composite.encode("utf-8")).hexdigest()


class SpokeCache:
    """Disk-based cache for SPOKE API responses."""

    def __init__(
        self,
        base_dir: str = "scripts/spoke_cache",
        ttl_hours: int = 24,
    ):
        """
        Initialize the cache.

        Args:
            base_dir: Base directory for cache storage (relative to project root).
            ttl_hours: Time-to-live in hours for cache entries.
        """
        self.base_dir = Path(base_dir)
        self.ttl = timedelta(hours=ttl_hours)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _entry_path(self, key: str) -> Path:
        """Get the file path for a cache entry."""
        return self.base_dir / f"{key}.json"

    def _is_expired(self, entry_path: Path) -> bool:
        """Check if a cache entry is expired based on TTL."""
        if not entry_path.exists():
            return True
        try:
            with open(entry_path, "r") as f:
                data = json.load(f)
            timestamp_str = data.get("timestamp")
            if timestamp_str is None:
                return True
            timestamp = datetime.fromisoformat(timestamp_str)
            return datetime.now() - timestamp > self.ttl
        except (json.JSONDecodeError, ValueError):
            return True

    def get(self, method: str, url: str, params: Optional[Dict] = None) -> Optional[Dict]:
        """
        Get a cached response.

        Args:
            method: HTTP method (GET, POST, etc.)
            url: Request URL
            params: Query parameters dict

        Returns:
            Cached dict with keys: status, headers, body, timestamp, or None if not found/expired.
        """
        key = _hash_key(method, url, params)
        entry_path = self._entry_path(key)
        if self._is_expired(entry_path):
            # Remove expired entry
            try:
                entry_path.unlink()
            except OSError:
                pass
            return None
        try:
            with open(entry_path, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

    def set(
        self,
        method: str,
        url: str,
        params: Optional[Dict],
        response: Dict[str, Any],
    ) -> None:
        """
        Store a response in the cache.

        Args:
            method: HTTP method
            url: Request URL
            params: Query parameters dict
            response: Dict with at least: status, headers, body, timestamp
        """
        key = _hash_key(method, url, params)
        entry_path = self._entry_path(key)
        entry_data = {
            "method": method,
            "url": url,
            "params": params or {},
            "status": response.get("status"),
            "headers": response.get("headers", {}),
            "body": response.get("body", {}),
            "timestamp": datetime.now().isoformat(),
        }
        with open(entry_path, "w") as f:
            json.dump(entry_data, f, indent=2)

    def has(self, method: str, url: str, params: Optional[Dict] = None) -> bool:
        """Check if a cached entry exists and is not expired."""
        key = _hash_key(method, url, params)
        entry_path = self._entry_path(key)
        return not self._is_expired(entry_path)

    def invalidate(self, method: str, url: str, params: Optional[Dict] = None) -> None:
        """Remove a cache entry."""
        key = _hash_key(method, url, params)
        entry_path = self._entry_path(key)
        try:
            entry_path.unlink()
        except OSError:
            pass

    def clear(self) -> None:
        """Clear all cache entries."""
        for f in self.base_dir.glob("*.json"):
            try:
                f.unlink()
            except OSError:
                pass

    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        total = 0
        valid = 0
        expired = 0
        for f in self.base_dir.glob("*.json"):
            total += 1
            if self._is_expired(f):
                expired += 1
            else:
                valid += 1
        return {
            "total_entries": total,
            "valid_entries": valid,
            "expired_entries": expired,
            "base_dir": str(self.base_dir),
        }
