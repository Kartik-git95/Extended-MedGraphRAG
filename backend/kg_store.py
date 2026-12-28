"""KG store adapters: one relation-retrieval interface, two implementations.

`KG_STORE` env switch decides (see config.py):

  rdflib  -> InMemoryKGStore   — dev/sandbox mode. The full CausalAMD graph is
                                held as an rdflib Graph (ontology + reified
                                relations with prov:wasDerivedFrom), exactly
                                the triples the baseline inserts into GraphDB,
                                plus a lookup index derived from that graph.
  graphdb -> GraphDBStore      — production mode. The same relation queries are
                                answered with SPARQL over the GraphDB REST
                                endpoint (queries ported from the baseline's
                                search_kg.py / bulk_relations.py patterns).

Both return `RetrievedRelation` records that carry provenance (pub_id), so the
chat pipeline can attach citations programmatically regardless of backend.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from pathlib import Path

import requests
from rdflib import Graph, URIRef
from rdflib.namespace import RDF

logger = logging.getLogger(__name__)

# --- vocabulary (same IRIs the baseline uses in GraphDB) -----------------------
ONT_NS = "http://www.semanticweb.org/lecualexandru/ontologies/2024/11/CausalAMD#"
PROV_NS = "http://www.w3.org/ns/prov#"
ONT_GRAPH = "http://www.semanticweb.org/lecualexandru/ontologies/2024/11/CausalAMD/"

_LOCAL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass
class RetrievedRelation:
    """One KG relation with provenance, as consumed by the chat pipeline."""
    subject_name: str
    subject_type: str
    predicate: str
    object_name: str
    object_type: str
    pub_id: str | None
    source: str = "llmkgraph"          # source tag for the hybrid layer (Task 5)

    def to_citation(self) -> dict:
        """The citation record attached to answers — built by code, never by the LLM."""
        return {
            "subject": self.subject_name,
            "predicate": self.predicate,
            "object": self.object_name,
            "pub_id": self.pub_id,
            "source": self.source,
        }

    def to_text(self) -> str:
        return f"{self.subject_name} {self.predicate} {self.object_name}"


# --- the interface ---------------------------------------------------------------


class KGStore(ABC):
    """Relation retrieval over the CausalAMD graph, backend-agnostic."""

    @abstractmethod
    def pairwise_relations(self, entity_names: set[str]) -> list[RetrievedRelation]:
        """Relations whose subject AND object are both among `entity_names`
        (the baseline's 2-hop-style connectivity step)."""

    @abstractmethod
    def relations_for_entities(self, entity_names: set[str]) -> list[RetrievedRelation]:
        """Every relation touching any of `entity_names` (baseline fallback step)."""

    @abstractmethod
    def relation_count(self) -> int:
        """Number of relations in the store (for health/reporting)."""


# --- dev mode: rdflib in-process --------------------------------------------------


class InMemoryKGStore(KGStore):
    """The whole CausalAMD graph in one rdflib Graph + a derived index.

    The RDF layer is not decoration: `build_graph.py` serializes this exact
    graph to data/kg_build/kg.trig (named graph + prov:wasDerivedFrom), and
    the laptop can diff it against the GraphDB contents. The fast lookup
    index is built *from* the RDF graph, so the two cannot disagree.
    """

    def __init__(self, rdf_graph: Graph, index: dict[str, dict]):
        self.graph = rdf_graph
        # index: entity local-name -> {"name", "type"} + "relations" on demand
        self._index = index

    # -- construction helpers (used by scripts/build_graph.py) ----------------

    @staticmethod
    def build_rdf(relations: list[dict], ontology_file: Path | None = None) -> Graph:
        """RDF identical to the baseline's SPARQL INSERTs into GraphDB:
        reified REL_<uuid> nodes, ont:relation_subject/predicate/object,
        prov:wasDerivedFrom publication, entity type declarations.
        """
        from kg_cleaning import sanitize_entity_name  # flat import (backend dir on sys.path)

        g = Graph(identifier=URIRef(ONT_GRAPH))
        if ontology_file and Path(ontology_file).exists():
            g.parse(str(ontology_file), format="xml")
            logger.info("parsed ontology %s (%d triples so far)", ontology_file, len(g))

        ont = lambda local: URIRef(f"{ONT_NS}{local}")
        prov_was = URIRef(f"{PROV_NS}wasDerivedFrom")

        for rel in relations:
            subj = ont(sanitize_entity_name(rel["entity1_name"]))
            obj = ont(sanitize_entity_name(rel["entity2_name"]))
            pred = ont(sanitize_entity_name(rel["relation_type"]))
            relation_node = ont(f"REL_{uuid.uuid4()}")
            g.add((relation_node, RDF.type, ont("RELATION")))
            g.add((relation_node, ont("relation_subject"), subj))
            g.add((relation_node, ont("relation_predicate"), pred))
            g.add((relation_node, ont("relation_object"), obj))
            pub_id = rel.get("pub_id")
            if pub_id:
                pub = ont(sanitize_entity_name(str(pub_id)))
                g.add((relation_node, prov_was, pub))
                g.add((pub, RDF.type, ont("PUBLICATION")))
            g.add((subj, RDF.type, ont(sanitize_entity_name(rel["entity1_type"]).upper())))
            g.add((obj, RDF.type, ont(sanitize_entity_name(rel["entity2_type"]).upper())))
        return g

    @classmethod
    def from_relations(cls, relations: list[dict], ontology_file: Path | None = None) -> "InMemoryKGStore":
        """Build from cleaned relation dicts (the dev/sandbox path)."""
        index: dict[str, dict] = {}
        for rel in relations:
            for side in ("entity1", "entity2"):
                name = rel[f"{side}_name"]
                if name not in index:
                    index[name] = {"name": name, "type": rel[f"{side}_type"], "relations": []}
        for rel in relations:
            key = f"{rel['entity1_name']}||{rel['relation_type']}||{rel['entity2_name']}||{rel.get('pub_id')}"
            record = RetrievedRelation(
                subject_name=rel["entity1_name"],
                subject_type=rel["entity1_type"],
                predicate=rel["relation_type"],
                object_name=rel["entity2_name"],
                object_type=rel["entity2_type"],
                pub_id=rel.get("pub_id"),
            )
            index[rel["entity1_name"]]["relations"].append((key, record))
            index[rel["entity2_name"]]["relations"].append((key, record))
        rdf = cls.build_rdf(relations, ontology_file)
        return cls(rdf, index)

    @classmethod
    def from_artifacts(cls, kg_jsonl: Path) -> "InMemoryKGStore":
        """Load the store from the artifact written by scripts/build_graph.py."""
        relations = [json.loads(line) for line in kg_jsonl.read_text().splitlines() if line.strip()]
        return cls.from_relations(relations)

    # -- queries ----------------------------------------------------------------

    def _dedup(self, pairs: list[tuple[str, RetrievedRelation]]) -> list[RetrievedRelation]:
        seen: set[str] = set()
        out: list[RetrievedRelation] = []
        for key, rec in pairs:
            if key not in seen:
                seen.add(key)
                out.append(rec)
        return out

    def pairwise_relations(self, entity_names: set[str]) -> list[RetrievedRelation]:
        # sorted(): set iteration order is hash-randomized per process — sorting
        # keeps retrieval (and therefore prompts/citations) reproducible run-to-run
        found: list[tuple[str, RetrievedRelation]] = []
        for name in sorted(entity_names):
            entry = self._index.get(name)
            if not entry:
                continue
            for key, rec in entry["relations"]:
                if rec.subject_name in entity_names and rec.object_name in entity_names:
                    found.append((key, rec))
        return self._dedup(found)

    def relations_for_entities(self, entity_names: set[str]) -> list[RetrievedRelation]:
        found: list[tuple[str, RetrievedRelation]] = []
        for name in sorted(entity_names):  # deterministic, see pairwise_relations
            entry = self._index.get(name)
            if not entry:
                continue
            found.extend((key, rec) for key, rec in entry["relations"])
        return self._dedup(found)

    def relation_count(self) -> int:
        return sum(1 for _ in self.graph.subjects(RDF.type, URIRef(f"{ONT_NS}RELATION")))

    def provenance_coverage(self) -> float:
        """Fraction of RELATION nodes carrying prov:wasDerivedFrom."""
        rel_nodes = list(self.graph.subjects(RDF.type, URIRef(f"{ONT_NS}RELATION")))
        if not rel_nodes:
            return 0.0
        with_prov = sum(
            1 for r in rel_nodes
            if (r, URIRef(f"{PROV_NS}wasDerivedFrom"), None) in self.graph
        )
        return with_prov / len(rel_nodes)


# --- production mode: GraphDB over SPARQL ----------------------------------------


class GraphDBStore(KGStore):
    """SPARQL-backed store. Query shapes ported from the baseline
    (search_kg.py / load_graphdb.py); talk to the REST endpoint directly so
    the client is mockable in unit tests (no live GraphDB in the sandbox).

    Entities in GraphDB live as sanitized local names; this store maps the
    pipeline's entity *names* to local names internally.
    """

    def __init__(self, base_url: str, repo_id: str, timeout: float = 60.0):
        from kg_cleaning import sanitize_entity_name
        self._sanitize = sanitize_entity_name
        self.base_url = base_url.rstrip("/")
        self.repo_id = self._validate_repo_id(repo_id)
        self.timeout = timeout

    def _validate_repo_id(self, repo_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", repo_id):
            raise ValueError(f"Invalid repository id: {repo_id!r}")
        return repo_id

    def _sparql(self, query: str) -> dict:
        r = requests.post(
            f"{self.base_url}/repositories/{self.repo_id}",
            data={"query": query},
            headers={"Accept": "application/sparql-results+json"},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()

    @staticmethod
    def _local_names_clause(names: set[str], sanitize) -> str:
        return " ".join(f"ont:{sanitize(n)}" for n in sorted(names))

    def _parse_bindings(self, data: dict) -> list[RetrievedRelation]:
        out: list[RetrievedRelation] = []
        for b in data.get("results", {}).get("bindings", []):
            out.append(RetrievedRelation(
                subject_name=b["subject"]["value"].split("#")[-1].replace("_", " "),
                subject_type=b.get("subjectType", {}).get("value", "").split("#")[-1].lower(),
                predicate=b["predicate"]["value"].split("#")[-1].replace("_", " "),
                object_name=b["object"]["value"].split("#")[-1].replace("_", " "),
                object_type=b.get("objectType", {}).get("value", "").split("#")[-1].lower(),
                pub_id=b.get("publication", {}).get("value", "").split("#")[-1].replace("_", ".") or None,
            ))
        return out

    def _select(self, names: set[str], both_sides: bool) -> list[RetrievedRelation]:
        names = {n for n in names if n}
        if not names:
            return []
        clause = self._local_names_clause(names, self._sanitize)
        join = "&&" if both_sides else "||"
        query = f"""
        PREFIX ont: <{ONT_NS}>
        PREFIX prov: <{PROV_NS}>
        SELECT ?relation ?subject ?predicate ?object ?publication ?subjectType ?objectType WHERE {{
            ?relation ont:relation_subject ?subject ;
                    ont:relation_predicate ?predicate ;
                    ont:relation_object ?object .
            FILTER (?subject IN ({clause}) {join} ?object IN ({clause}))
            OPTIONAL {{ ?relation prov:wasDerivedFrom ?publication . }}
            OPTIONAL {{ ?subject a ?subjectType . FILTER(STRSTARTS(STR(?subjectType), "{ONT_NS}") && ?subjectType != ont:Entity) }}
            OPTIONAL {{ ?object a ?objectType . FILTER(STRSTARTS(STR(?objectType), "{ONT_NS}") && ?objectType != ont:Entity) }}
        }} ORDER BY ?relation LIMIT 200
        """
        return self._parse_bindings(self._sparql(query))

    def pairwise_relations(self, entity_names: set[str]) -> list[RetrievedRelation]:
        return self._select(entity_names, both_sides=True)

    def relations_for_entities(self, entity_names: set[str]) -> list[RetrievedRelation]:
        return self._select(entity_names, both_sides=False)

    def relation_count(self) -> int:
        query = f'PREFIX ont: <{ONT_NS}> SELECT (COUNT(?r) AS ?n) WHERE {{ ?r a ont:RELATION }}'
        data = self._sparql(query)
        return int(data["results"]["bindings"][0]["n"]["value"])
