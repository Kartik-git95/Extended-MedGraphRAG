"""spaCy query analysis — ported from the LLMKGraph baseline
(backend/weaviate_rag/query_analyzer.py, MIT licence), rule for rule:
noun chunks, keyword extraction, subject-verb-object triples, negation flag.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import spacy

logger = logging.getLogger(__name__)

_nlp = None


def _get_nlp():
    global _nlp
    if _nlp is None:
        _nlp = spacy.load("en_core_web_sm")
    return _nlp


def analyze_query(query: str) -> dict[str, Any]:
    """Analyze the question exactly like the baseline chatbot does."""
    start_time = time.time()
    doc = _get_nlp()(query)

    entities = [ent.text for ent in doc.ents]
    noun_phrases = [chunk.text for chunk in doc.noun_chunks]

    keywords = []
    for token in doc:
        if (token.pos_ in ["NOUN", "PROPN"]
                or token.tag_ == "VBG"
                or (token.pos_ == "ADJ" and token.text.lower() not in _nlp.Defaults.stop_words)):
            keywords.append(token.text)

    relationships = []
    for token in doc:
        if token.pos_ == "VERB":
            subjects = [s.text for s in token.lefts if s.dep_ in ("nsubj", "nsubjpass")]
            objects = [o.text for o in token.rights if o.dep_ in ("dobj", "pobj")]
            if subjects and objects:
                relationships.append({
                    "subject": subjects[0],
                    "verb": token.lemma_,
                    "object": objects[0],
                })

    has_negation = any(token.dep_ == "neg" for token in doc)

    return {
        "entities": entities,
        "noun_phrases": noun_phrases,
        "keywords": keywords,
        "relationships": relationships,
        "has_negation": has_negation,
        "processing_time": time.time() - start_time,
    }
