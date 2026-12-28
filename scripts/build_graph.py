#!/usr/bin/env python3
"""Build the CausalAMD knowledge graph from the shipped relations JSONs.

    python scripts/build_graph.py                # dev artifacts (sandbox + laptop)
    python scripts/build_graph.py --target graphdb   # production: upload to GraphDB

What it does
------------
1. Load the relations JSONs listed in backend/config.py (DeepSeek clinical
   trials + publications).
2. Clean them with the baseline's own rules (backend/kg_cleaning.py — port of
   LLMKGraph disambiguation): normalize names, drop self/empty relations,
   de-duplicate, majority-vote entity typing.
3. HARD-CHECK the baseline's headline numbers and fail loudly otherwise:
   exactly 12,245 relations, 12 entity types, 8 relation types, 100% with
   provenance (pub_id).
4. Build the RDF graph (ontology + reified relations with
   prov:wasDerivedFrom) — the same triples the baseline inserts into GraphDB —
   and write dev artifacts to data/kg_build/:
       kg.jsonl          cleaned relations (fast load for the rdflib store)
       entities.json    unique entities for the BM25 index
       kg.trig          the RDF graph, named graph included (port to GraphDB
                        to diff against production contents)
       build_summary.json  counts for /api/health and the report
5. Print the per-entity-type and per-relation-type tables.

`--target graphdb` additionally creates the repository (config GRAPHDB_REPO,
default amd_hybrid) in a running GraphDB and uploads the relations as SPARQL
INSERT DATA batches (port of the baseline's load_graphdb.py loader).
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import uuid
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

from kg_cleaning import (  # noqa: E402
    refine_relations, sanitize_entity_name,
    VALID_ENTITY_TYPES, VALID_RELATION_TYPES,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
log = logging.getLogger("build_graph")

# --- the numbers the baseline paper reports (verified in Task 1) -------------
EXPECTED_RELATIONS = 12_245
EXPECTED_ENTITY_TYPES = 12
EXPECTED_RELATION_TYPES = 8
EXPECTED_PROVENANCE = 1.0


def load_raw_relations(relations_files: list[str]) -> list[dict]:
    raw: list[dict] = []
    for rel_path in relations_files:
        path = REPO_ROOT / rel_path if not Path(rel_path).is_absolute() else Path(rel_path)
        if not path.exists():
            # fall back to the data dir layout
            path = REPO_ROOT / "data" / rel_path
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            data = data.get("relations", [])
        log.info("loaded %d raw relations from %s", len(data), path)
        raw.extend(r for r in data if isinstance(r, dict))
    return raw


def hard_checks(relations: list[dict]) -> dict:
    """Fail the build if any baseline headline number is off."""
    entity_types = {r["entity1_type"] for r in relations} | {r["entity2_type"] for r in relations}
    relation_types = {r["relation_type"] for r in relations}
    with_prov = sum(1 for r in relations if r.get("pub_id"))

    checks = {
        "relation_count": (len(relations), EXPECTED_RELATIONS, len(relations) == EXPECTED_RELATIONS),
        "entity_types": (len(entity_types), EXPECTED_ENTITY_TYPES,
                         len(entity_types) == EXPECTED_ENTITY_TYPES),
        "relation_types": (len(relation_types), EXPECTED_RELATION_TYPES,
                            len(relation_types) == EXPECTED_RELATION_TYPES),
        "provenance": (with_prov / len(relations) if relations else 0.0, EXPECTED_PROVENANCE,
                       relations and with_prov == len(relations)),
    }
    failed = [name for name, (_, _, ok) in checks.items() if not ok]
    if failed:
        for name, (got, want, _) in checks.items():
            log.error("CHECK %-14s got=%s want=%s %s", name, got, want,
                      "OK" if checks[name][2] else "FAIL")
        raise SystemExit(
            f"HARD CHECK FAILED: {', '.join(failed)}. "
            "The cleaned graph no longer matches the baseline's published numbers "
            "(12,245 relations / 12 entity types / 8 relation types / 100% provenance). "
            "Do not continue with a silently different graph."
        )
    for name, (got, want, _) in checks.items():
        log.info("CHECK %-14s got=%s want=%s OK", name, got, want)
    return {
        "relation_count": len(relations),
        "entity_types": sorted(entity_types),
        "relation_types": sorted(relation_types),
        "provenance_fraction": with_prov / len(relations),
    }


def build_entities(relations: list[dict]) -> list[dict]:
    """Unique entities with their resolved type (first occurrence wins ties)."""
    seen: dict[str, dict] = {}
    for rel in relations:
        for side in ("entity1", "entity2"):
            name = rel[f"{side}_name"]
            if name not in seen:
                seen[name] = {"name": name, "type": rel[f"{side}_type"]}
    return list(seen.values())


def print_tables(entity_counts: Counter, relation_counts: Counter, entities: int) -> None:
    print("\n=== Entity types (across both sides) ===")
    for etype, count in entity_counts.most_common():
        print(f"  {etype:<14} {count:>6}")
    print(f"  {'TOTAL unique':<14} {entities:>6}")

    print("\n=== Relation types ===")
    for rtype, count in relation_counts.most_common():
        print(f"  {rtype:<14} {count:>6}")

    print(f"\nEntities: {entities}   Relations: {sum(relation_counts.values())}")


def write_artifacts(relations: list[dict], entities: list[dict], summary: dict,
                    out_dir: Path, ontology_file: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    (out_dir / "kg.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in relations), encoding="utf-8")
    (out_dir / "entities.json").write_text(json.dumps(entities), encoding="utf-8")

    from kg_store import InMemoryKGStore
    rdf = InMemoryKGStore.build_rdf(relations, ontology_file)
    rdf.serialize(destination=str(out_dir / "kg.trig"), format="trig")
    summary = {**summary,
               "rdflib_triples": len(rdf),
               "artifacts": ["kg.jsonl", "entities.json", "kg.trig", "build_summary.json"]}
    (out_dir / "build_summary.json").write_text(json.dumps(summary, indent=2))
    log.info("wrote artifacts to %s (rdflib graph: %d triples)", out_dir, len(rdf))


# --- production: GraphDB upload (port of the baseline loader) ------------------


def graphdb_upload(relations: list[dict], graphdb_url: str, repo_id: str,
                   ontology_file: Path, batch_size: int = 200) -> None:
    import requests

    ONT_NS = "http://www.semanticweb.org/lecualexandru/ontologies/2024/11/CausalAMD#"
    ONT_GRAPH = "http://www.semanticweb.org/lecualexandru/ontologies/2024/11/CausalAMD/"
    prefixes = (
        "PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>\n"
        f"PREFIX ont: <{ONT_NS}>\n"
        "PREFIX prov: <http://www.w3.org/ns/prov#>\n"
    )

    def create_repository() -> None:
        r = requests.get(f"{graphdb_url}/rest/repositories",
                         headers={"Accept": "application/json"}, timeout=30)
        r.raise_for_status()
        if repo_id in {x["id"] for x in r.json()}:
            log.info("repository %s already exists", repo_id)
            return
        config = (
            '@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n'
            '@prefix rep: <http://www.openrdf.org/config/repository#> .\n'
            '@prefix sr: <http://www.openrdf.org/config/repository/sail#> .\n'
            '@prefix sail: <http://www.openrdf.org/config/sail#> .\n'
            '@prefix graphdb: <http://www.ontotext.com/config/graphdb#> .\n'
            f'[] a rep:Repository ;\n  rep:repositoryID "{repo_id}" ;\n'
            f'  rdfs:label "AMD hybrid KG (Task 2)" ;\n'
            '  rep:repositoryImpl [\n'
            '      rep:repositoryType "graphdb:SailRepository" ;\n'
            '      sr:sailImpl [\n'
            '          sail:sailType "graphdb:Sail" ;\n'
            '          graphdb:ruleset "rdfsplus-optimized"\n'
            '        ]\n'
            '    ] .\n'
        )
        r = requests.post(f"{graphdb_url}/rest/repositories",
                          files={"config": ("config.ttl", config, "text/turtle")}, timeout=60)
        r.raise_for_status()
        log.info("created repository %s", repo_id)

    def post_statements(data: bytes, content_type: str) -> None:
        r = requests.post(f"{graphdb_url}/repositories/{repo_id}/statements",
                          data=data, headers={"Content-Type": content_type}, timeout=300)
        r.raise_for_status()

    create_repository()
    post_statements(ontology_file.read_bytes(), "application/rdf+xml")
    log.info("uploaded ontology")

    for i in range(0, len(relations), batch_size):
        batch = relations[i:i + batch_size]
        parts = [f"INSERT DATA {{ GRAPH <{ONT_GRAPH}> {{\n"]
        for rel in batch:
            subj = f"ont:{sanitize_entity_name(rel['entity1_name'])}"
            obj = f"ont:{sanitize_entity_name(rel['entity2_name'])}"
            pred = f"ont:{sanitize_entity_name(rel['relation_type'])}"
            rel_node = f"ont:REL_{uuid.uuid4()}"
            triple = (
                f"{rel_node} rdf:type ont:RELATION ;\n"
                f"  ont:relation_subject {subj} ;\n"
                f"  ont:relation_predicate {pred} ;\n"
                f"  ont:relation_object {obj} ;\n"
            )
            pub_id = rel.get("pub_id")
            if pub_id:
                pub = f"ont:{sanitize_entity_name(str(pub_id))}"
                triple += f"  prov:wasDerivedFrom {pub} .\n{pub} rdf:type ont:PUBLICATION .\n"
            else:
                triple = triple.rstrip(" ;\n") + " .\n"
            triple += (f"{subj} rdf:type ont:{sanitize_entity_name(rel['entity1_type']).upper()} .\n"
                      f"{obj} rdf:type ont:{sanitize_entity_name(rel['entity2_type']).upper()} .\n")
            parts.append(triple + "\n")
        parts.append("}}")
        post_statements(("".join(parts)).encode(), "application/sparql-update")
        log.info("uploaded batch %d/%d (%d relations)", i // batch_size + 1,
                 (len(relations) + batch_size - 1) // batch_size, len(batch))

    count_query = (f"PREFIX ont: <{ONT_NS}> "
                   "SELECT (COUNT(?r) AS ?n) WHERE { ?r a ont:RELATION }")
    r = requests.post(f"{graphdb_url}/repositories/{repo_id}", data={"query": count_query},
                      headers={"Accept": "application/sparql-results+json"}, timeout=60)
    r.raise_for_status()
    n = int(r.json()["results"]["bindings"][0]["n"]["value"])
    log.info("GraphDB %s now holds %d RELATION nodes", repo_id, n)
    if n != len(relations):
        raise SystemExit(f"GraphDB count mismatch: uploaded {len(relations)}, counted {n}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", choices=["local", "graphdb"], default="local",
                    help="'local' writes dev artifacts; 'graphdb' uploads to a running GraphDB")
    ap.add_argument("--out-dir", default=None, help="artifact dir (default data/kg_build)")
    ap.add_argument("--skip-checks", action="store_true",
                    help="proceed even if the hard checks fail (NOT for the real build)")
    args = ap.parse_args()

    from config import settings
    raw = load_raw_relations(list(settings.relations_files))
    log.info("raw relations: %d", len(raw))

    relations = refine_relations(raw)
    log.info("cleaned relations: %d", len(relations))

    try:
        summary = hard_checks(relations)
    except SystemExit as exc:
        if args.skip_checks:
            log.warning("skip-checks set, continuing anyway: %s", exc)
            summary = {"relation_count": len(relations)}
        else:
            raise

    entities = build_entities(relations)
    entity_counts = Counter()
    for rel in relations:
        entity_counts[rel["entity1_type"]] += 1
        entity_counts[rel["entity2_type"]] += 1
    relation_counts = Counter(r["relation_type"] for r in relations)

    out_dir = Path(args.out_dir) if args.out_dir else settings.kg_build_dir
    write_artifacts(relations, entities, summary, out_dir, settings.ontology_file)

    print_tables(entity_counts, relation_counts, len(entities))

    if args.target == "graphdb":
        graphdb_upload(relations, settings.graphdb_url, settings.graphdb_repo,
                       settings.ontology_file)

    print("\nTask 2 graph build COMPLETE. Artifacts in:", out_dir)


if __name__ == "__main__":
    main()
