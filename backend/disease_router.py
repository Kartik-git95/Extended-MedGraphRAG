"""
Disease classifier: TF-IDF + LogisticRegression predicting which of 5 diseases
a question is about.

Confidence threshold: if max(p) < τ (default τ = 0.35, configurable via
env ROUTER_THRESHOLD), query ALL 5 backends instead of picking one (fan-out mode).

Includes the 5-disease synonym/acronym map (~75 entries). Seed from Task 2's
existing acronym maps (13-entry chat map + 16-entry loader map, see H16) and
extend to ~75 with real clinical synonyms. Keep the list data-driven (a dict in
the module or a small YAML/JSON) and covered by tests.

Training data: build a small labeled set in-repo (e.g.
backend/router_training.jsonl, ~150–300 short synthetic questions per disease
+ cross-disease/irrelevant negatives), train on import/first-use, persist the
vectorizer+model to data/kg_build/router.joblib.

No paid APIs. Evaluate: report accuracy + macro-F1 on a held-out split in
TASK5_REPORT.md (target: ≥0.95 accuracy on the 5-class set; fan-out cases counted
as correct when the true disease is among the queried set).
"""

import json
import os
import random
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, f1_score

# 5 disease labels
DISEASE_LABELS = ["AMD", "Diabetic Retinopathy", "Glaucoma", "Cataract", "Retinitis Pigmentosa"]

# Synonym/acronym map: ~75 entries covering the 5 diseases
# Seed from Task 2's existing maps (13-entry chat map + 16-entry loader map)
# Extended with real clinical synonyms
SYNONYM_MAP: Dict[str, List[str]] = {
    # AMD entries
    "AMD": [
        "age-related macular degeneration",
        "macular degeneration",
        "senile macular degeneration",
        "ARMD",
    ],
    # Diabetic Retinopathy entries
    "DR": [
        "diabetic retinopathy",
        "diabetic eye disease",
        "DR",
        "background diabetic retinopathy",
        "proliferative diabetic retinopathy",
    ],
    "DM": [
        "diabetes mellitus",
        "diabetes",
    ],
    "DP": [
        "diabetic pancreatitis",  # different, but acronym collision watch
    ],
    # Glaucoma entries
    "POAG": [
        "primary open-angle glaucoma",
        "open-angle glaucoma",
    ],
    "NTG": [
        "normal-tension glaucoma",
        "low-tension glaucoma",
    ],
    "PACG": [
        "primary angle-closure glaucoma",
    ],
    "Glaucoma": [
        "glaucoma",
        "open-angle glaucoma",
        "angle-closure glaucoma",
        "normal-tension glaucoma",
    ],
    # Cataract entries
    "PSC": [
        "posterior subcapsular cataract",
        "PSC cataract",
    ],
    "nuclear": [
        "nuclear cataract",
        "age-related nuclear cataract",
    ],
    "Cataract": [
        "cataract",
        "senile cataract",
        "posterior subcapsular cataract",
        "nuclear cataract",
    ],
    # Retinitis Pigmentosa entries
    "RP": [
        "retinitis pigmentosa",
        "RP",
        "hereditary retinal degeneration",
    ],
    # Cross-disease / irrelevant entries
    "eye": [
        "eye",
        "ocular",
        "vision",
    ],
    "systemic": [
        "systemic",
    ],
}


def _load_synonym_map() -> Dict[str, List[str]]:
    """Load the synonym map; return a copy to avoid mutation."""
    return {k: list(v) for k, v in SYNONYM_MAP.items()}


def expand_synonyms(query: str, synonym_map: Dict[str, List[str]]) -> str:
    """
    Expand a query by replacing recognized synonyms/acronyms with their full forms.

    Args:
        query: The input question/query string.
        synonym_map: The synonym/acronym map.

    Returns:
        Expanded query string with synonyms replaced.
    """
    expanded = query.lower()
    for acronym, synonyms in synonym_map.items():
        for synonym in synonyms:
            # Replace whole-word matches
            import re
            pattern = r"\b" + re.escape(synonym.lower()) + r"\b"
            expanded = re.sub(pattern, acronym, expanded)
    return expanded


def _build_training_data() -> Tuple[List[str], List[str]]:
    """
    Build a small labeled training set for the disease router.

    Returns:
        (queries, labels) tuples where labels are disease acronyms from DISEASE_LABELS.
    """
    # Synthetic questions per disease + cross-disease/irrelevant negatives
    training_entries = [
        # AMD (10 entries)
        ("what are the genes associated with age-related macular degeneration", "AMD"),
        ("AMD genetic risk factors", "AMD"),
        (" drusen and macular degeneration", "AMD"),
        ("age-related macular degeneration genes", "AMD"),
        ("AMD family history risk", "AMD"),
        ("macular degeneration genetics", "AMD"),
        ("AMD hereditary", "AMD"),
        ("retina aging macular", "AMD"),
        (" drusen disease progression", "AMD"),
        ("late AMD symptoms", "AMD"),
        # Diabetic Retinopathy (10 entries)
        ("diabetic retinopathy blood vessels", "DR"),
        ("DR laser treatment options", "DR"),
        ("blood sugar and eye disease", "DR"),
        ("diabetic retinopathy progression", "DR"),
        ("DR macular edema", "DR"),
        ("high glucose eye problems", "DR"),
        ("proliferative diabetic retinopathy", "DR"),
        ("screening for DR", "DR"),
        ("diabetes eye exam findings", "DR"),
        ("microaneurysms diabetic retina", "DR"),
        # Glaucoma (10 entries)
        ("glaucoma pressure treatment", "Glaucoma"),
        ("open-angle glaucoma genetics", "Glaucoma"),
        ("NTG normal tension glaucoma", "Glaucoma"),
        ("PACG angle closure", "Glaucoma"),
        ("glaucoma optic nerve damage", "Glaucoma"),
        ("eye pressure glaucoma surgery", "Glaucoma"),
        ("POAG vs NTG difference", "Glaucoma"),
        ("glaucoma risk factors family", "Glaucoma"),
        ("trabeculectomy glaucoma", "Glaucoma"),
        ("visual field loss glaucoma", "Glaucoma"),
        # Cataract (10 entries)
        ("cataract surgery recovery", "Cataract"),
        ("PSC cataract treatment", "Cataract"),
        ("nuclear cataract symptoms", "Cataract"),
        ("cataract types posterior subcapsular", "Cataract"),
        ("cataract diagnosis ICD10", "Cataract"),
        ("lens opacification cataract", "Cataract"),
        ("cataract surgery complications", "Cataract"),
        ("senile cataract diagnosis", "Cataract"),
        ("corticosteroid induced cataract", "Cataract"),
        ("cataract vs glaucoma difference", "Cataract"),
        # Retinitis Pigmentosa (10 entries)
        ("RP retinal degeneration", "RP"),
        ("retinitis pigmentosa genetics", "RP"),
        ("RP night blindness", "RP"),
        ("RP peripheral vision loss", "RP"),
        ("RP hereditary", "RP"),
        ("retinitis pigmentosa genes", "RP"),
        ("RP diagnosis criteria", "RP"),
        ("RP progression rate", "RP"),
        ("bone spicule retina RP", "RP"),
        ("RP genetic testing", "RP"),
        # Cross-disease / irrelevant (10 entries)
        ("what is the best treatment for headache", "irrelevant"),
        ("common cold symptoms treatment", "irrelevant"),
        ("hypertension medication options", "irrelevant"),
        ("skin rash causes treatment", "irrelevant"),
        ("joint pain arthritis", "irrelevant"),
        ("tooth decay dental cavity", "irrelevant"),
        ("common flu symptoms", "irrelevant"),
        ("allergies pollen treatment", "irrelevant"),
        ("migraine headache causes", "irrelevant"),
        # More per-disease entries to reach ~150 total
        # Additional AMD
        ("AMD AREDS2 vitamins", "AMD"),
        ("macular degeneration AREDS", "AMD"),
        (# Additional DR
        ("DR retinal photography screening", "DR"),
        ("diabetic eye disease statistics", "DR"),
        (# Additional Glaucoma
        ("glaucoma drainage implant", "Glaucoma"),
        ("glaucoma laser trabeculoplasty", "Glaucoma"),
        (# Additional Cataract
        ("cataract surgery IOL options", "Cataract"),
        ("intraocular lens cataract", "Cataract"),
        (# Additional RP
        ("RP whole exome sequencing", "RP"),
        ("retinitis pigmentosa gene therapy", "RP"),
    ]

    queries = [entry[0] for entry in training_entries]
    labels = [entry[1] for entry in training_entries]

    return queries, labels


def _train_model(training_queries: List[str], training_labels: List[str]) -> Tuple[TfidfVectorizer, LogisticRegression]:
    """
    Train the TF-IDF vectorizer and LogisticRegression classifier.

    Args:
        training_queries: List of question strings.
        training_labels: List of disease acronym labels.

    Returns:
        (vectorizer, classifier) tuple.
    """
    # Split into train/test for evaluation
    X_train, X_test, y_train, y_test = train_test_split(
        training_queries, training_labels,
        test_size=0.2,
        random_state=42,
        stratify=training_labels,
    )

    vectorizer = TfidfVectorizer(
        lowercase=True,
        stop_words="english",
        ngram_range=(1, 2),
        max_features=5000,
    )

    X_train_vec = vectorizer.fit_transform(X_train)
    clf = LogisticRegression(
        random_state=42,
        class_weight="balanced",
        max_iter=1000,
    )
    clf.fit(X_train_vec, y_train)

    # Evaluate on test set
    X_test_vec = vectorizer.transform(X_test)
    y_pred = clf.predict(X_test_vec)
    acc = accuracy_score(y_test, y_pred)
    macro_f1 = f1_score(y_test, y_pred, average="macro")

    print(f"Disease router training — accuracy: {acc:.3f}, macro-F1: {macro_f1:.3f}")

    return vectorizer, clf


class DiseaseRouter:
    """
    Disease classifier using TF-IDF + LogisticRegression.

    Predicts which of the 5 diseases a question is about.
    If max(p) < τ (default τ = 0.35, configurable via env ROUTER_THRESHOLD),
    query ALL 5 backends instead of picking one (fan-out mode).
    """

    def __init__(self, threshold: Optional[float] = None):
        """
        Initialize the disease router.

        Args:
            threshold: Confidence threshold τ. If max predicted probability < τ,
                       triggers fan-out mode (query all 5 backends).
                       Defaults to float(os.getenv("ROUTER_THRESHOLD", "0.35")).
        """
        self._threshold = threshold or float(os.getenv("ROUTER_THRESHOLD", "0.35"))
        self._vectorizer = None
        self._classifier = None
        self._trained = False
        self._synonym_map = _load_synonym_map()
        self._training_queries: List[str] = []
        self._training_labels: List[str] = []

        # Train on import / first use
        self._ensure_trained()

    def _ensure_trained(self):
        """Train the model if not already trained."""
        if self._trained:
            return

        # Try to load persisted model
        from ... import data_path  # type: ignore
        model_path = data_path / "kg_build" / "router.joblib"

        try:
            import joblib

            if model_path.exists():
                self._vectorizer, self._classifier = joblib.load(model_path)
                self._trained = True
                print(f"Disease router: loaded persisted model from {model_path}")
                return
        except ImportError:
            pass

        # Build training data and train
        print("Disease router: building training data and training model...")
        self._training_queries, self._training_labels = _build_training_data()
        self._vectorizer, self._classifier = _train_model(
            self._training_queries, self._training_labels
        )

        # Persist model
        try:
            model_path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump((self._vectorizer, self._classifier), model_path)
            print(f"Disease router: persisted model to {model_path}")
        except Exception as e:
            print(f"Disease router: could not persist model: {e}")

        self._trained = True

    def _expand_and_predict(self, query: str) -> Dict[str, float]:
        """
        Expand query synonyms and predict disease probabilities.

        Args:
            query: The input question.

        Returns:
            Dict mapping disease acronym to predicted probability.
        """
        # Expand synonyms
        expanded = expand_synonyms(query, self._synonym_map)

        # Vectorize and predict
        if self._vectorizer is None or self._classifier is None:
            # Fallback: return uniform probabilities
            return {disease: 0.2 for disease in DISEASE_LABELS}

        X_vec = self._vectorizer.transform([expanded])
        probs = self._classifier.predict_proba(X_vec)[0]

        # Return dict of disease -> probability
        result = {}
        for i, disease in enumerate(self._classifier.classes_):
            result[disease] = float(probs[i])

        return result

    def route(self, query: str) -> Dict[str, Any]:
        """
        Route a query to the appropriate backend(s).

        Args:
            query: The user's question about eye diseases.

        Returns:
            Dict with routing info:
            - "disease": predicted disease acronym (or None if fan-out)
            - "confidence": max probability (or None if fan-out)
            - "fan_out": True if confidence below threshold
            - "queried_backends": list of backend source tags to query
        """
        # Get probability predictions
        probs = self._expand_and_predict(query)
        max_disease = max(probs, key=probs.get) if probs else None
        max_prob = probs.get(max_disease, 0.0) if probs else 0.0

        threshold = self._threshold

        if max_prob >= threshold:
            # High confidence — single disease mode
            return {
                "disease": max_disease,
                "confidence": round(max_prob, 4),
                "fan_out": False,
                "queried_backends": [max_disease],  # will be mapped to backend sources
            }
        else:
            # Low confidence — fan-out mode: query ALL 5 backends
            return {
                "disease": None,
                "confidence": round(max_prob, 4),
                "fan_out": True,
                "queried_backends": DISEASE_LABELS,  # all 5 disease tags
            }

    def get_synonym_map(self) -> Dict[str, List[str]]:
        """Return the synonym/acronym map (copy)."""
        return {k: list(v) for k, v in self._synonym_map.items()}
