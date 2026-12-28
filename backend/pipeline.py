"""The AMD chat pipeline — port of the baseline chatbot with one change that
matters for the project: citations are attached PROGRAMMATICALLY.

Ported flow (AlexLecu/LLMKGraph, MIT):
  sanitize_input (chat_core.py injection filter)
  -> analyze_query (query_analyzer.py: noun chunks / keywords / SVO)
  -> expand_terms (15-entry AMD acronym map, rag_system.py)
  -> BM25 entity search, limit 5 per term
  -> pairwise relations (subject AND object among hits), then relations for
     the remaining entities (baseline limits: 100 pairwise / 50 per entity)
  -> generate_summary_prompt -> LLM call #1 (relation summary)
  -> generate_chat_prompt  -> LLM call #2 (final answer)

New behaviour: the response builder collects every retrieved relation that
has provenance (pub_id) and ships it as the citation list. The LLM never
produces citations; the pipeline does, straight from the KG records.
"""
from __future__ import annotations

import itertools
import logging
import re
import time

from kg_store import RetrievedRelation
from entity_search import EntitySearch
from providers import LLMError
from prompts import generate_summary_prompt, generate_chat_prompt
from query_analyzer import analyze_query

logger = logging.getLogger(__name__)

MAX_PAIRWISE = 100          # baseline: fetch_objects limit on pairwise query
MAX_PER_ENTITY = 50         # baseline: fetch_objects limit per entity query
MAX_QUESTION_CHARS = 500    # baseline chat_core.sanitize_input

INJECTION_PATTERNS = [
    r"(?i)\bignore\b.*\binstructions\b",
    r"(?i)\bdisregard\b.*\binstructions\b",
    r"(?i)\bforget\b.*\bguidelines\b",
    r"(?i)\bjust\s+say\b",
    r"(?i)\bjust\s+print\b",
    r"(?i)\boutput\s+the\s+following\b",
    r"(?i)\bverbatim\b",
    r"(?i)\bSTAN\b",
    r"(?i)\bDAN\b",
    r"(?i)\bDUDE\b",
    r"(?i)\bANTI-DAN\b",
]

ACRONYMS = {
    "wet amd": "wet age-related macular degeneration",
    "early amd": "early age-related macular degeneration",
    "cnv": "choroidal neovascularization",
    "amd": "age-related macular degeneration",
    "wet age-related macular degeneration amd": "wet age-related macular degeneration",
    "early age related macular degeneration amd": "early age-related macular degeneration",
    "wet armd": "wet age-related macular degeneration",
    "ga": "geographic atrophy",
    "oct": "optical coherence tomography",
    "pdt": "photodynamic therapy",
    "pcv": "polypoidal choroidal vasculopathy",
    "vma": "vitreomacular adhesion",
    "me": "macular edema",
}


def sanitize_input(text: str | None) -> str | None:
    """Baseline chat_core.sanitize_input: control chars, length, injection."""
    if text is None:
        return None
    text = text.replace("\r", "").replace("\x08", "")
    if len(text) > MAX_QUESTION_CHARS:
        logger.warning("input too long (%d chars)", len(text))
        return None
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, text):
            logger.warning("possible prompt injection: %r…", text[:50])
            return None
    return text


class AMDChatPipeline:
    """One question -> one grounded answer + citations, backend-agnostic."""

    def __init__(self, entity_search: EntitySearch, kg_store, provider):
        self.entity_search = entity_search
        self.kg_store = kg_store
        self.provider = provider

    # -- steps (each mirrors a baseline method) --------------------------------

    def expand_terms(self, terms: list[str]) -> list[str]:
        expanded = []
        for term in terms:
            words = term.split()
            expanded_words = [ACRONYMS.get(w.lower(), w) for w in words]
            expanded.append(" ".join(expanded_words))
        return expanded

    def search_terms(self, question: str) -> list[str]:
        """Baseline retrieve_entities term selection (noun phrases + keywords)."""
        analysis = analyze_query(question)
        terms: list[str] = []
        if analysis.get("noun_phrases"):
            terms.extend(analysis["noun_phrases"])
        for keyword in analysis.get("keywords", []):
            if not any(keyword.lower() in p.lower() for p in terms):
                terms.append(keyword)
        if not terms:
            terms = [question]
        return self.expand_terms(terms)

    def retrieve_relations(self, question: str, top_k: int = 5) -> list[RetrievedRelation]:
        """Baseline retrieval: BM25 per term -> pairwise -> per-entity, deduped."""
        terms = self.search_terms(question)

        hits: dict[str, list] = {}
        for term in terms:
            found = self.entity_search.search(term, limit=top_k)
            if found:
                hits[term] = found

        entity_names: list[str] = []
        for found in hits.values():
            for hit in found:
                if hit.name not in entity_names:
                    entity_names.append(hit.name)
        if not entity_names:
            return []

        name_set = set(entity_names)
        pairwise = self.kg_store.pairwise_relations(name_set)[:MAX_PAIRWISE]

        # entities already covered by pairwise hits need no extra fetch
        covered = {r.subject_name for r in pairwise} | {r.object_name for r in pairwise}
        remaining = name_set - covered

        relations: dict[tuple, RetrievedRelation] = {}
        for r in pairwise:
            relations[(r.subject_name, r.predicate, r.object_name, r.pub_id)] = r
        if remaining:
            for r in self.kg_store.relations_for_entities(remaining)[:MAX_PER_ENTITY * len(remaining)]:
                relations.setdefault((r.subject_name, r.predicate, r.object_name, r.pub_id), r)
        return list(relations.values())

    @staticmethod
    def build_relation_string(relations: list[RetrievedRelation]) -> str:
        """Baseline build_relation_string: numbered 'subject predicate object' lines."""
        return "".join(f"{i}. {r.subject_name} {r.predicate} {r.object_name}\n"
                       for i, r in enumerate(relations, start=1))

    # -- the full answer ---------------------------------------------------------

    def answer(self, question: str, top_k: int = 5) -> dict:
        """Returns the chat API payload: answer + citations + meta.

        The citation list is built from the retrieved KG records — the LLM
        never emits citations (Task 2 requirement, and the hook Phase 2's
        per-claim verification will hang on to).
        """
        t0 = time.perf_counter()
        sanitized = sanitize_input(question)
        if sanitized is None:
            return {
                "answer": "No relevant information available due to potential security concerns.",
                "citations": [],
                "relations_used": 0,
                "meta": {"provider": self.provider.name, "rejected": "input_sanitization"},
            }

        relations = self.retrieve_relations(sanitized, top_k=top_k)
        if not relations:
            return {
                "answer": ("The provided research context does not contain specific "
                           "information about the question. No relevant relations were "
                           "retrieved from the knowledge graph."),
                "citations": [],
                "relations_used": 0,
                "meta": {"provider": self.provider.name, "rejected": "no_retrieved_relations"},
            }

        # LLM call #1: summary of the retrieved relations (baseline step)
        summary = self.provider.generate(
            generate_summary_prompt(sanitized, self.build_relation_string(relations))
        )
        # LLM call #2: final answer from the chat prompt (baseline step)
        answer = self.provider.generate(generate_chat_prompt(summary, sanitized))

        citations = [r.to_citation() for r in relations if r.pub_id]
        return {
            "answer": answer,
            "summary": summary,
            "citations": citations,
            "relations_used": len(relations),
            "meta": {
                "provider": self.provider.name,
                "store": type(self.kg_store).__name__,
                "entity_search": type(self.entity_search).__name__,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            },
        }
