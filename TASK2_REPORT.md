# TASK 2 REPORT — CausalAMD Graph Build + AMD Chatbot with Citations

This is what was built and verified. Read this before running anything.

## 1. What was built (all inside your Extended-MedGraphRAG repo)

| Component | File | What it does |
|---|---|---|
| Cleaning port | `backend/kg_cleaning.py` | The baseline's `refine_relations` (name normalization, dedup, majority-vote typing), ported rule-for-rule |
| KG store adapters | `backend/kg_store.py` | One interface, two modes: `InMemoryKGStore` (rdflib, dev) and `GraphDBStore` (SPARQL, production) |
| Entity search adapters | `backend/entity_search.py` | `BM25LocalIndex` (dev) and `WeaviateEntitySearch` (production) — same interface |
| Query analysis | `backend/query_analyzer.py` | The baseline's spaCy analysis (noun chunks, keywords, SVO triples) |
| Prompts | `backend/prompts.py` | The baseline's summary prompt + the full AMD RESEARCH ASSISTANT prompt (8 principles + checklist) |
| LLM providers | `backend/providers.py` | `mock` / `ollama` / `groq` behind one interface, one env switch |
| Chat pipeline | `backend/pipeline.py` | The baseline's two-LLM-call flow + **citations attached programmatically** from KG records (never by the LLM) |
| Chat API | `backend/main_api.py` | `POST /api/chat` is live (the 501 placeholder is gone); health reports KG status + active modes |
| Graph build | `scripts/build_graph.py` | Loads the real relations JSONs, applies cleaning, **hard-checks 12,245 / 12 / 8 / 100%**, writes `data/kg_build/` artifacts + `kg.trig` RDF export, optional `--target graphdb` upload |
| Weaviate loader | `scripts/load_weaviate.py` | Creates Entity/Relation/Publication collections + ingests the cleaned graph (laptop/docker only) |
| Chat UI | `frontend/src/views/ChatView.vue` | Chat at `/chat`: answer + citation list (PubMed links) + mode panel (provider, KG, store, search) |
| Tests | `tests/` (6 files) | 43 pytest cases, all passing |

## 2. What was actually RUN and VERIFIED here (real, not claimed)

- **Graph build on the real data**: raw 12,712 → cleaned **12,245 relations**, **12 entity types**, **8 relation types**, **100% provenance** — all four hard checks PASS. rdflib graph: 69,708 triples (incl. ontology). 7,313 unique entities.
- **Three acceptance questions** (mock provider, dev store): all answered with real citations. Example: *"Does smoking increase the risk of AMD?"* → 240 relations retrieved, 240 citations, first one `smoking --cause--> age-related macular degeneration (NCT00342251)`. Latency 15–380 ms.
- **pytest: 43 passed** (cleaning rules, build integrity, BM25 retrieval, citation integrity vs KG records, prompt-injection rejection, ollama/groq clients against mocked HTTP, GraphDB SPARQL shape against mocked HTTP).
- **API check**: `uvicorn main_api:app` + `POST /api/chat` returns answer + citations + meta; `/api/health` reports `kg: built, 12245 relations`.
- **Browser check**: the Vue ChatView was opened in a real browser (agent-browser), question asked, answer + citations rendered, zero page errors. `vite build` + `vue-tsc` type-check both pass.

## 3. Real vs mocked table (the honest part)

| Piece | Status |
|---|---|
| Relations data (12,245), ontology, pipeline code, tests | REAL — executed on the real data |
| Chat answers | REAL pipeline + **mock LLM** (deterministic text) — citations are real KG records |
| GraphDB SPARQL client, Weaviate client, Ollama/Groq clients | Written + unit-tested against **mocked HTTP** — first live run is on your laptop |
| `docker compose up`, `--target graphdb` upload, `load_weaviate.py` | Written, not runnable here (no Docker) — laptop steps below |

## 4. Run it on your laptop (in order)

**A. No-Docker quick path (works immediately, offline):**
```bash
# after pulling Task 2 into your venv: pip install rank-bm25   (one new dependency)
python scripts/build_graph.py          # writes data/kg_build/ (~2 s, hard checks)
set LLM_PROVIDER=mock                  # Windows; or LLM_PROVIDER=mock on Linux/mac
python -m uvicorn main_api:app --port 8000 --app-dir backend
cd frontend && npm run dev             # open http://localhost:5173/#/chat
```
Then switch `.env` to `LLM_PROVIDER=ollama` (with Ollama running and `llama3.2:3b` pulled) for real generated answers — same pipeline, no code change.

**B. Full docker stack (production mode):**
```bash
docker compose up --build              # graphdb + weaviate + backend + frontend
python scripts/build_graph.py --target graphdb    # uploads ontology + 12,245 relations to GraphDB
python scripts/load_weaviate.py --reset           # Entity/Relation/Publication collections
# open http://localhost:5173/#/chat — KG_STORE=graphdb + ENTITY_SEARCH=weaviate are the
# compose defaults inside containers
```

**C. Groq (online free tier):** `LLM_PROVIDER=groq` + `GROQ_API_KEY=...` in `.env`.

## 5. Numbers you can quote in your report

- 12,245 relations / 12 entity types / 8 relation types / 100% provenance — **re-verified by execution** (not just copied from the paper).
- Entity histogram: disease 8,790 · treatment 3,720 · biomarker 2,813 · symptom 2,571 · body_part 1,927 · risk_factor 1,241 · test 1,194 · gene 915 · complication 741 · progression 373 · prognosis 188 · comorbidity 17.
- Relation histogram: affect 3,853 · cause 2,302 · treat 1,865 · present 1,331 · diagnose 1,223 · improve 957 · prevent 618 · aggravate 96.
- 7,313 unique entities; 69,708 RDF triples including the ontology.
- Two LLM calls per question (baseline behaviour — see REPRODUCTION_NOTES H15).

## 6. New reproduction hazards recorded (REPRODUCTION_NOTES.md)

- **H15**: the baseline makes TWO LLM calls per question (summary + answer) — token costs are 2x.
- **H16**: the acronym map exists in two sizes (13 chat / 16 loader) — the paper's "~15" sits between them.
- **H17**: baseline retrieval limits (100 pairwise / 50 per entity) mean prompts of 150–240 relations per question — keep for fidelity, but measure tokens in Task 9.
- **H18**: the baseline chatbot serves relations from Weaviate, not GraphDB — your report describes GraphDB; Task 2 implements the report's architecture and documents the difference.

## 7. Still owed (unchanged)

Task 3 (32-cell accuracy verification) → Task 4 (SPOKE coverage) → Task 5 (hybrid retrieval + router). Phase 2 untouched. Stopped after Task 2 for your review, per the workflow rule.

## 8. Commit

`3c097a6 Task 2: CausalAMD graph build + AMD chatbot with programmatic citations` — on top of your `57cd194` (main). A git patch file is included (`task2.patch`) if you prefer `git am` over copying files; or just replace your working tree with the zip and `git add -A && git commit` yourself.
