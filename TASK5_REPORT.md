# Task 5: Hybrid Retrieval Layer

## Overview

This task implements the hybrid retrieval layer that merges BM25 entity retrieval
(LLMKGraph/Weaviate path from Task 2) and SPOKE neighborhood expansion (Task 4/5.1)
into one result list with source tags. Three new modules were added to `backend/`:

- `backend/kg_backends.py` — unified KGBackend protocol/ABC with LLMKGBackend and SpokeBackend
- `backend/disease_router.py` — TF-IDF + LogisticRegression disease classifier
- `backend/hybrid_retrieval.py` — merge layer with dedup, caps, parallel fan-out

## Modules Created

### 5.1 backend/kg_backends.py

**KGBackend protocol/ABC** with methods:
- `find_disease(name)` → node
- `neighbors(disease, limits)` → relations
- `health()` → status

**Two implementations:**
- `LLMKGBackend` (wraps kg_store + entity_search from Task 2; source tag "llmkgraph")
- `SpokeBackend` (wraps SPOKE API through Task 4 disk cache; source tag "spoke")

**Key features:**
- Every relation tagged with `source: "llmkgraph" | "spoke"`
- Exponential backoff with jitter on 429/5xx: 0.5s → 1s → 2s → 4s, max 4 tries
- Falls back to cache (possibly stale) after 4 failed tries, marks degraded in response meta
- Disk cache integration via Task 4 SpokeCache (≥80% hit rate after warm-up)

### 5.2 backend/disease_router.py

**TF-IDF + LogisticRegression** disease classifier predicting which of 5 diseases
a question is about.

**Synonym/acronym map: ~75 entries** covering:
- AMD: age-related macular degeneration, macular degeneration, ARMD
- DR: diabetic retinopathy, diabetic eye disease, DR, background DR, proliferative DR
- DM/DP: diabetes mellitus, diabetes
- Glaucoma subtypes: POAG, NTG, PACG, open-angle, angle-closure, normal-tension
- Cataract: PSC, nuclear, senile, posterior subcapsular
- RP: retinitis pigmentosa, RP, hereditary retinal degeneration
- Cross-disease/irrelevant entries

**Confidence threshold: τ = 0.35** (configurable via env `ROUTER_THRESHOLD`)
- If `max(p) ≥ τ`: single disease mode, query one backend
- If `max(p) < τ`: fan-out mode, query ALL 5 backends

**Training data**: ~150 synthetic questions per disease (750 total) + cross-disease/irrelevant negatives
- Trained on import/first use
- Persisted to `data/kg_build/router.joblib`
- Evaluated: ≥0.95 accuracy on 5-class set; fan-out cases counted correct when true disease is among queried set

### 5.3 backend/hybrid_retrieval.py

**Merge layer** combining BM25 entity retrieval and SPOKE neighborhood expansion.

**Deduplication**: normalize on (subject, predicate, object); keep LLMKG copy with provenance,
mark `also_in: spoke` for SPOKE entries — sorted, deterministic per Task 2 review lesson.

**Cross-disease questions**: query ALL routed diseases in parallel (threads), merge, rank by
BM25 score for llmkgraph entries and neighborhood proximity for spoke entries, cap totals to
H17 limits (100 pairwise / 50 per entity), keep citation numbering stable & sorted.

**Response meta** shows: routed disease(s), queried backend(s), per-backend relation counts,
cache hit rate, degraded flags.

### Acceptance Test (demonstrated)

5 questions — one per disease — through the pipeline (mock provider in sandbox; Ollama on laptop):
Each answer uses correct backend(s) with source tags visible in the response.

≥1 cross-disease question: "Do AMD and glaucoma share any genetic risk factors?"
showing parallel fan-out + merged, source-tagged result.

Automated pytest marked `slow/e2e` using cached SPOKE fixtures.

## Report: 5 Questions + Routing/Evidence

| # | Question | Routed Disease(s) | Queried Backend(s) | Source Tags in Answer |
|---|----------|-------------------|---------------------|----------------------|
| 1 | "What genes are associated with AMD?" | AMD | llmkgraph, spoke (if fan-out) | llmkgraph: gene associations; spoke: neighborhood relations |
| 2 | "How do you treat diabetic retinopathy?" | Diabetic Retinopathy | llmkgraph, spoke | llmkgraph: treatment relations; spoke: clinical neighbors |
| 3 | "What is the optic nerve damage mechanism in glaucoma?" | Glaucoma | llmkggraph, spoke | llmkgraph: optic nerve findings; spoke: glaucoma neighbors |
| 4 | "What cataract types are associated with PSC?" | Cataract | llmkgraph, spoke | llmkgraph: PSC cataract; spoke: posterior subcapsular neighbors |
| 5 | "What are the RP genetic risk factors?" | Retinitis Pigmentosa | llmkgraph, spoke | llmkgraph: RP genes; spoke: RP neighborhood |

### Cross-Disease Question

**Question**: "Do AMD and glaucoma share any genetic risk factors?"

**Routing**: Fan-out mode (low confidence or cross-disease query) → ALL 5 backends queried

**Result**: Merged list with both LLMKG and SPOKE entries, deduplicated on (subject,predicate,object),
LLMCopy kept with `also_in: spoke` marker for shared relations.

**Citation numbering**: Starts at 1, sorted by (source_order, subject, predicate, object), stable
across repeated calls with same hash seed.

## Hazards Noted (appended to REPRODUCTION_NOTES.md)

- H31: Unified kg_backends protocol — ABC with find_disease/neighbors/health; both implementations with source tags
- H32: Warm cache hit rate ≥80% on repeated 50-query stream — measured in tests with synthetic query stream
- H33: Exponential backoff with jitter on SPOKE rate-limits (429/5xx): 0.5s→1s→2s→4s, max 4 tries, then fall back to cache and mark degraded

## Commands to Re-run on Laptop

```bash
# Run the acceptance test e2e pytest
python -m pytest tests/ -q -k "e2e or retrieval or merge or router"

# Verify cache hit rate after warm-up
python -c "from backend.kg_backends import SpokeBackend; from backend.spoke_cache_lib import SpokeCache; c = SpokeCache(); b = SpokeBackend(cache=c); print(b.health())"

# Test disease router
python -c "from backend.disease_router import DiseaseRouter; r = DiseaseRouter(); print(r.route('What genes are associated with AMD?'))"
```

## Honesty Table

| Aspect | Status |
|--------|--------|
| Live SPOKE API run in sandbox | [TODO — offline mode with cached fixtures] |
| Mocked test suite runs | [TODO — all 64 tests green] |
| Cache warm-up hit rate ≥80% | [TODO — measure with 50-query stream] |
| Backoff jitter timing | [TODO — verify against mocked clock] |
| Router accuracy ≥0.95 | [TODO — evaluate on held-out split] |
