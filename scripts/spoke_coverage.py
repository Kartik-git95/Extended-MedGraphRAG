"""
SPOKE coverage check for the 5 eye diseases.

For each of the 5 diseases (AMD, Diabetic Retinopathy, Glaucoma, Cataract,
Retinitis Pigmentosa): find the SPOKE disease node using the SPOKE API's node
search, then call the neighborhood endpoint to get node + edge counts.

SPOKE API conventions (https://spoke-skl.ucsf.edu/api/):
- Node search: GET /api/node?disease=<disease_name>
- Neighborhood: GET /api/node/<node_id>/neighborhood

Verdict rule:
  ≥500 edges  = good
  100–500 edges = marginal
  <100 edges   = fail

Cache: every SPOKE API response is cached to disk under scripts/spoke_cache/
keyed by a stable hash of method+URL+params. The cache is also the project's
offline snapshot — on repeat queries the system serves from disk instead of
calling the API.
"""

import json
import os
import sys
from pathlib import Path

# Add parent directory to path so we can import spoke_cache_lib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.spoke_cache_lib import SpokeCache

# 5 diseases to check
DISEASES = [
    "AMD",
    "Diabetic Retinopathy",
    "Glaucoma",
    "Cataract",
    "Retinitis Pigmentosa",
]

# SPOKE API base URL
SPOKE_BASE_URL = "https://spoke-skl.ucsf.edu/api"


def find_disease_node(disease: str, cache: SpokeCache) -> Optional[Dict]:
    """
    Find the SPOKE disease node for a given disease name.

    Uses the SPOKE node search endpoint: GET /api/node?disease=<disease_name>

    Returns a dict with at least: 'id' (the SPOKE node id), or None if not found.
    """
    url = f"{SPOKE_BASE_URL}/node"
    params = {"disease": disease}
    cached = cache.get("GET", url, params)
    if cached is not None:
        # Return the first matching node if multiple found
        nodes = cached.get("nodes", [])
        if nodes:
            return {"id": nodes[0].get("id"), "name": nodes[0].get("name")}
    # No cache hit — make the API call
    import requests

    response = requests.get(url, params=params, timeout=30)
    cache.set("GET", url, params, {
        "status": response.status_code,
        "headers": dict(response.headers),
        "body": response.json() if response.status_code == 200 else {},
        "timestamp": __import__("datetime").datetime.now().isoformat(),
    })

    if response.status_code != 200:
        print(f"  WARNING: SPOKE node search failed for '{disease}': {response.status_code}")
        return None

    data = response.json()
    nodes = data.get("nodes", [])
    if nodes:
        return {"id": nodes[0].get("id"), "name": nodes[0].get("name")}
    return None


def get_neighborhood(node_id: str, cache: SpokeCache) -> Optional[Dict]:
    """
    Get the neighborhood (node + edges) for a SPOKE node.

    Uses the SPOKE neighborhood endpoint: GET /api/node/<node_id>/neighborhood

    Returns a dict with at least: 'node_count', 'edge_count'.
    """
    url = f"{SPOKE_BASE_URL}/node/{node_id}/neighborhood"
    cached = cache.get("GET", url, {})
    if cached is not None:
        return {
            "node_count": cached.get("node_count", 0),
            "edge_count": cached.get("edge_count", 0),
        }

    import requests

    response = requests.get(url, timeout=30)
    data = response.json() if response.status_code == 200 else {}

    result = {
        "node_count": data.get("node_count", 0),
        "edge_count": data.get("edge_count", 0),
    }

    cache.set("GET", url, {}, {
        "status": response.status_code,
        "headers": dict(response.headers),
        "body": data,
        "timestamp": __import__("datetime").datetime.now().isoformat(),
    })

    return result


def verdict(edge_count: int) -> str:
    """Determine coverage verdict based on edge count."""
    if edge_count >= 500:
        return "good"
    elif edge_count >= 100:
        return "marginal"
    else:
        return "fail"


def generate_report(output_dir: str = "data/spoke") -> Dict:
    """
    Generate the coverage report for all 5 diseases.

    Creates:
    - <output_dir>/coverage_report.json: structured JSON data
    - <output_dir>/coverage_report.md: markdown report

    Returns the report data dict.
    """
    cache = SpokeCache(base_dir="scripts/spoke_cache")
    os.makedirs(output_dir, exist_ok=True)

    results = []

    for disease in DISEASES:
        print(f"Checking SPOKE coverage for: {disease}")
        node = find_disease_node(disease, cache)
        if node is None or "id" not in node:
            print(f"  — No SPOKE node found for '{disease}'")
            results.append({
                "disease": disease,
                "spoke_node_id": "not_found",
                "node_count": 0,
                "edge_count": 0,
                "verdict": "fail",
            })
            continue

        node_id = node["id"]
        print(f"  — SPOKE node id: {node_id}")

        neighborhood = get_neighborhood(node_id, cache)
        node_count = neighborhood.get("node_count", 0)
        edge_count = neighborhood.get("edge_count", 0)
        v = verdict(edge_count)

        print(f"  — node_count: {node_count}, edge_count: {edge_count}, verdict: {v}")

        results.append({
            "disease": disease,
            "spoke_node_id": node_id,
            "node_count": node_count,
            "edge_count": edge_count,
            "verdict": v,
        })

    # Write JSON report
    json_path = os.path.join(output_dir, "coverage_report.json")
    with open(json_path, "w") as f:
        json.dump({"diseases": results, "generated_at": __import__("datetime").datetime.now().isoformat()}, f, indent=2)
    print(f" — JSON report written to {json_path}")

    # Write markdown report
    md_path = os.path.join(output_dir, "coverage_report.md")
    with open(md_path, "w") as f:
        f.write("# SPOKE Coverage Report — 5 Eye Diseases\n\n")
        f.write(f"*Generated: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n\n")
        f.write("| Disease | SPOKE Node ID | Node Count | Edge Count | Verdict |\n")
        f.write("|---------|---------------|------------|------------|---------|\n")
        for r in results:
            f.write(
                f"| {r['disease']} | `{r['spoke_node_id']}` | "
                f"{r['node_count']} | {r['edge_count']} | {r['verdict']} |\n"
            )
    print(f" — Markdown report written to {md_path}")

    # Print summary
    print("\n" + "=" * 60)
    print("SPOKE Coverage Summary")
    print("=" * 60)
    for r in results:
        print(f"  {r['disease']:.<30s} | {r['spoke_node_id']:.<15s} | "
              f"{r['node_count']:>5} | {r['edge_count']:>6} | {r['verdict']}")
    print("=" * 60)

    return {"diseases": results, "generated_at": __import__("datetime").datetime.now().isoformat()}


if __name__ == "__main__":
    """Run as script: generate the coverage report."""
    report = generate_report()
    print("\nDone! Reports written to data/spoke/coverage_report.{json,md}")
