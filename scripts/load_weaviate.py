#!/usr/bin/env python3
"""Create the Weaviate schema and load the cleaned AMD graph (production).

Port of the baseline's create_schema.py + ingest_from_json.py (MIT), adapted
to this repo: it reads the artifacts written by scripts/build_graph.py
(data/kg_build/kg.jsonl) instead of re-running the extraction JSONs.

Laptop / docker usage (Weaviate must be up, e.g. via docker compose):

    python scripts/load_weaviate.py            # schema + data
    python scripts/load_weaviate.py --reset    # delete collections first

Creates the three baseline collections (vectorizer disabled — BM25 only):
    Entity(name, type)
    Publication(name)
    Relation(relation_predicate) + refs relation_subject / relation_object /
    hasPublication — so relation fetches carry provenance like GraphDB.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
log = logging.getLogger("load_weaviate")

try:
    from weaviate.classes.config import Configure, DataType, Property, ReferenceProperty
except ImportError as exc:  # pragma: no cover - laptop-only script
    raise SystemExit(
        "weaviate-client v4 is required for this script (it is in requirements.txt; "
        "install it in the project venv: pip install 'weaviate-client>=4.10.4,<5')"
    ) from exc

from config import settings  # noqa: E402

COLLECTIONS = ("Relation", "Publication", "Entity")  # delete order: references first


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reset", action="store_true",
                    help="delete the three collections before (re)creating them")
    args = ap.parse_args()

    kg_jsonl = settings.kg_build_dir / "kg.jsonl"
    if not kg_jsonl.exists():
        raise SystemExit(f"missing {kg_jsonl} — run scripts/build_graph.py first")
    relations = [json.loads(l) for l in kg_jsonl.read_text().splitlines() if l.strip()]
    log.info("loading %d cleaned relations into Weaviate", len(relations))

    from weaviate.client import WeaviateClient
    from weaviate.connect import ConnectionParams

    with WeaviateClient(
        ConnectionParams(
            http=settings.weaviate_host, http_port=settings.weaviate_http_port,
            grpc=settings.weaviate_host, grpc_port=settings.weaviate_grpc_port,
            http_secure=False, grpc_secure=False,
        )
    ) as client:
        if args.reset:
            for name in COLLECTIONS:
                if client.collections.exists(name):
                    client.collections.delete(name)
                    log.info("deleted existing collection %s", name)

        client.collections.create(
            name="Entity",
            properties=[
                Property(name="name", data_type=DataType.TEXT),
                Property(name="type", data_type=DataType.TEXT),
            ],
            vectorizer_config=Configure.Vectorizer.none(),
        )
        client.collections.create(
            name="Publication",
            properties=[Property(name="name", data_type=DataType.TEXT)],
            vectorizer_config=Configure.Vectorizer.none(),
        )
        client.collections.create(
            name="Relation",
            properties=[Property(name="relation_predicate", data_type=DataType.TEXT)],
            references=[
                ReferenceProperty(name="relation_subject", target_collection="Entity"),
                ReferenceProperty(name="relation_object", target_collection="Entity"),
                ReferenceProperty(name="hasPublication", target_collection="Publication"),
            ],
            vectorizer_config=Configure.Vectorizer.none(),
        )
        log.info("schema created (BM25 only, vectorizer disabled)")

        entities = client.collections.get("Entity")
        publications = client.collections.get("Publication")
        rel_col = client.collections.get("Relation")

        entity_uuid, pub_uuid = {}, {}
        with entities.batch.dynamic() as batch:
            for r in relations:
                for name, etype in ((r["entity1_name"], r["entity1_type"]),
                                    (r["entity2_name"], r["entity2_type"])):
                    if name in entity_uuid:
                        continue
                    entity_uuid[name] = batch.add_object(
                        {"name": name, "type": str(etype or "entity").upper()})
        log.info("%d entities", len(entity_uuid))

        with publications.batch.dynamic() as batch:
            for r in relations:
                pub = r.get("pub_id")
                if pub and pub not in pub_uuid:
                    pub_uuid[pub] = batch.add_object({"name": pub})
        log.info("%d publications", len(pub_uuid))

        with rel_col.batch.dynamic() as batch:
            for r in relations:
                refs = {
                    "relation_subject": entity_uuid[r["entity1_name"]],
                    "relation_object": entity_uuid[r["entity2_name"]],
                }
                if r.get("pub_id") in pub_uuid:
                    refs["hasPublication"] = pub_uuid[r["pub_id"]]
                batch.add_object({"relation_predicate": r["relation_type"]}, references=refs)

        failed = (len(rel_col.batch.failed_objects) + len(entities.batch.failed_objects)
                  + len(publications.batch.failed_objects))
        log.info("%d relations written, %d batch failures", len(relations), failed)
        for col in ("Entity", "Relation", "Publication"):
            total = client.collections.get(col).aggregate.over_all(total_count=True).total_count
            log.info("Weaviate %s count: %d", col, total)


if __name__ == "__main__":
    main()
