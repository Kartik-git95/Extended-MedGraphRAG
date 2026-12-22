# Reproduction Notes — hazards found while reproducing the LLMKGraph baseline

Project: Hybrid KG-RAG for 5 ophthalmology diseases (Phase 1).
Baseline: **AlexLecu/LLMKGraph** @ `d886479` (main, 2026-10-19), MIT, exactly 114 commits — matches the paper's claim (Lecu, Groza & Hawizy, IEEE Access 2025, DOI 10.1109/ACCESS.2025.3643370).
Started: 2026-12-21. This file is appended to at every task; hazards marked ⚠ UNVERIFIED could not be confirmed without Docker.

## H1. Baseline repository identification — resolved
- The project brief left the baseline URL as a `[PASTE ...]` placeholder; the report PDF only linked the *competing* repo (BaranziniLab/KG_RAG).
- Identified via web search + GitHub API: `AlexLecu/LLMKGraph`, license SPDX `MIT`, 114 commits, default branch `main`, 37 stars. CITATION.cff matches the paper authors.
- **Impact:** none after resolution. **Action:** pinned to commit `d886479` for everything below.

## H2. Ontology counts in the report do not match the shipped ontology — CONFIRMED MISMATCH
- Report/task spec: "CausalAMD ontology (30 classes, 26 object properties)".
- Shipped `data/CausalAMD_ont.rdf`: **15 owl:Class + 13 owl:ObjectProperty** (12 entity classes + Entity/RELATION/PUBLICATION; 8 causal relations + relation_subject/predicate/object).
- Shipped `data/amd_repo.rdf` is even smaller and legacy: different namespace (`untitled-ontology-6`), ~294 direct triples, **no `ont:RELATION` reification and no `prov:wasDerivedFrom`** (grep count: 0).
- **Impact:** our `scripts/build_graph.py` must count/verify against the *shipped* 15/13 ontology; the report figure needs correction or a source for the 30/26 numbers. **Action:** build script validates against the shipped RDF; discrepancy recorded here and in the report errata.

## H3. README quick-start loads the WRONG graph — CONFIRMED MISMATCH
- README says: create repo `amd_repo`, import `data/amd_repo.rdf` → but that file is the legacy export above (~294 triples, another namespace), not the 12,245-relation graph.
- The real data path is `deploy/server/load_graphdb.py`: create repo + ontology, then load `Extracted_Relations/2025-03-12/Deepseek_V3_Relations_{ct,pubs}.json` through `add_bulk_relations_to_kg` (reified RELATION nodes + provenance, cleaned by `refine_relations`).
- The chatbot's Weaviate is likewise built from those two JSONs (`deploy/chatbot/start.sh`), not from `amd_repo.rdf`.
- **Action:** our Task-2 build script follows the load_graphdb.py path (JSON → clean → SPARQL INSERT with provenance). README hazard documented.

## H4. Baseline deps use `>=` minimum pins only — reproducibility risk
- `backend/requirements.txt` pins nothing exactly (e.g. `flask>=3.1.3,<4`, `spacy>=3.7.0,<4`). Comment in-file says this is deliberate for Dependabot.
- **Impact:** `pip install -r` today resolves a different environment than the authors' (already visible: baseline allows spaCy 3.7→3.8, openai 2.5→4).
- **Action:** we ship `requirements.lock.txt` (exact freeze, 91 packages incl. sha256-pinned `en_core_web_sm` wheel) generated on Python 3.11.9; `requirements.txt` keeps the ranges as source of truth.

## H5. GraphDB 10.8 Docker image specifics — partially UNVERIFIED ⚠
- Tag `ontotext/graphdb:10.8.0` verified on Docker Hub (published 2024-11-11, amd64+arm64).
- Official 10.8 doc pages for docker specifics are 404 (`/documentation/10.8/docker.html`); the current [graphdb-docker repo](https://github.com/Ontotext-AD/graphdb-docker) documents **GraphDB 12 only** and its MIGRATION.md confirms the pre-12 layout: install `/opt/graphdb/dist`, home `/opt/graphdb/home`, **data `/opt/graphdb/home/data`** (used by our volume mount), root user, import dir `/root/graphdb-import`.
- The 10.x branch Dockerfile (eclipse-temurin:11-jdk-alpine) installs **curl + wget** → healthcheck with curl is safe on 10.8. Entrypoint is `/opt/graphdb/dist/bin/graphdb` with CMD args appended → compose `command:`/env `GDB_JAVA_OPTS` appending behaviour taken from there.
- **UNVERIFIED:** whether GraphDB 10.8 Free requires clicking "Accept" in the Workbench EULA on first start and whether REST/SPARQL work before that. Docs reachable (licensing.html) do not say. **Action:** treat first GraphDB start as manual: open http://localhost:7200 and accept if prompted; `/rest/repositories` is used by scripts with a retry loop.

## H6. Weaviate version and BM25 config
- Image `semitechnologies/weaviate:1.28.2` manifest verified reachable (HTTP 200) — matches baseline pin (their `docker-compose-weaviate.yml` and chatbot Dockerfile ARG).
- Baseline README §Technologies says "text2vec-transformers" but their production chatbot sets `DEFAULT_VECTORIZER_MODULE: none` + `ENABLE_MODULES: ''` (BM25 only) — the README is misleading; our stack is BM25-only per the paper/deploy reality and the project spec.
- `DEFAULT_VECTORIZER_MODULE` is deprecated/ignored from Weaviate v1.40 (docs) — harmless at 1.28.2; recorded so nobody "upgrades" Weaviate casually.

## H7. Baseline chatbot answers carry no citations — gap we must fill
- `rag_system.py` fetches publication references (`hasPublication`) but discards them; the prompt (`backend/prompts.py`) asks for a bare summary. The Vue chat shows no source links even though every relation has `pub_id` provenance.
- Also: baseline makes **two LLM calls per question** (context summarisation + final answer via `generate_chat_prompt`).
- **Action (Phase 1):** our chat API returns answer + structured `sources` (per-relation `pub_id` links); Task 2 wires it, Task 5 keeps source tags through the hybrid merge.

## H8. Baseline input sanitiser can reject legitimate questions
- `sanitize_input` hard-drops >500-char questions and pattern-blocks words like "verbatim", "STAN", "DAN" (case-insensitive, e.g. a question quoting a guideline could trip `verbatim`). Frontend enforces 500 chars too (MAX_CHARS).
- **Action:** we keep the 500-char cap (spec-compatible) but the Phase-1 rejection list is the same as baseline for reproduction fidelity; revisit in Phase 2.

## H9. Evaluation CSVs vs "8 models × 4 question types = 32 cells"
- Repo ships per-model CSVs for **11** model folders (GPT-5-mini, Gemma-1B/4B/12B, LLama-3B/8B/70B, Mistral-7B, Mistral-8x7B, Qwen3-3B, SmolLM3-3B), each with `1hop/2hop × MCQ/true_and_false`.
- README's table shows only **7** models on 1-hop; paper reportedly claims 8 models. The mapping CSV-folder → paper-model must be fixed in Task 3 (e.g. "LLama-3B" = Llama 3.2-3B).
- Verified benchmark JSONs ship only for MCQ + true/false (no open-ended in `verified/`).
- **Action:** Task 3 computes all cells for all 11 folders, flags any cell ±0.02 from the paper's published value (paper table to be transcribed into the script), and reports which folders are excluded from the paper's 8.

## H10. SPOKE DNS failure on some resolvers — CONFIRMED environmental hazard
- `spoke.rbvi.ucsf.edu` failed DNS via the local ISP resolver (Kerala Vision `dnsknr.keralavision`) but resolves via 8.8.8.8/1.1.1.1 → CNAME `spoke.cgl.ucsf.edu` → 169.230.27.11.
- API reachable when the name resolves (HTTPS 404 on `/api/v1/` root is expected — no handler there).
- **Action:** all SPOKE code accepts `SPOKE_IP_OVERRIDE` (requests `--resolve`-style pinning) and caches every response on disk; cache doubles as the offline snapshot.

## H11. Baseline ships no pytest suite; CI is import-only
- Baseline CI byte-compiles and imports `app` (plus frontend build). No unit tests anywhere.
- **Action:** our project adds pytest for router/backends/cache/merge (Task 5) — a deliberate addition, not baseline parity.

## H12. Full 5,000-abstract corpus not redistributed
- Only `data/abstracts_with_id.json` (100 abstracts sample) ships; the 5,000-abstract Dimensions corpus and the 100 clinical-trial texts do not. Relations JSONs are redistributable (repo license note: research use).
- **Impact:** we can rebuild the *graph* exactly (from relations) but cannot re-run the *extraction* stage. Documented; extraction re-run is out of Phase-1 scope.

## H13. Docker Desktop absent on the target laptop (Task-1 environment)
- `docker`/`docker compose` not installed (checked PATH + `C:\Program Files\Docker`); WSL2 Ubuntu distro exists but stopped; `winget` available.
- **Action:** README gives `winget install Docker.DockerDesktop` + WSL2 setup; all Task-1 artefacts were validated statically (YAML/structure/doctor) because no Docker engine exists in this build environment. Marked UNVERIFIED-HERE wherever only a real `docker compose up` can confirm.

## H14. Host port 8080 is claimed twice — in the baseline AND in our first compose draft
- Baseline: its Vue frontend container publishes `8080:8080` (`docker-compose.yml`, `vuejs-app`) and its Weaviate publishes `${WEAVIATE_HTTP_PORT:-8080}:8080` (`backend/weaviate_rag/docker-compose-weaviate.yml`). The chat page needs BOTH stacks running, so on one machine they collide unless `WEAVIATE_HTTP_PORT=8081` is set — that override is documented only in a comment inside the weaviate compose file.
- Ours: the compose file shipped with the first Task-1 report repeated the mistake (`weaviate` and `frontend` both `"8080:8080"`). Found when the UI was opened; Docker would have refused the second binding at `up`. The 25 static checks did not look for duplicate host ports.
- **Action:** frontend is on **5173** everywhere (container nginx + `npm run dev`); Weaviate keeps 8080. `validate_compose.py` now fails on any host port bound by two services and checks nginx listens on the published container port.

## Verification log (Task 1)
- Baseline clone: 347 tracked files; `git rev-list --count HEAD` = 114; MIT LICENSE present.
- **12,245-relation claim CONFIRMED** by running the baseline's own `refine_relations` on the shipped JSONs: raw 12,712 (1,414 clinical trials + 11,298 publications) → cleaned 12,245 (dedup + name normalisation + majority-vote typing), 12,245/12,245 carry `pub_id` provenance; entity types used = 12 (matches paper), relation types used = 8 (matches paper). Type histogram: disease 8,790 · treatment 3,720 · biomarker 2,813 · symptom 2,571 · body_part 1,927 · risk_factor 1,241 · test 1,194 · gene 915 · complication 741 · progression 373 · prognosis 188 · comorbidity 17.
- Python 3.11.9 venv created; all 91 locked packages installed and import-smoke-tested (spacy en_core_web_sm parses noun chunks; sklearn TF-IDF+LR; weaviate-client 4.25.1; rdflib 7.6.0; fastapi; openai 3.74.1; ollama 0.6.5).
- Data copied from baseline into `data/`: ontology + legacy RDF, 5 relations JSONs (DeepSeek ct+pubs, GPT-3.5, GPT-4o-mini, Mistral), 6+4 benchmark JSONs (incl. `verified/`), 11 per-model CSV sets, 100-abstract sample. 49 MB.
- **Erratum, same day, after the Task-1 report:** the compose file first shipped bound host port 8080 twice (see H14) and the report's URL table gave the UI as `localhost:8080`. Fixed: UI is `localhost:5173`; validator extended (see count below). Also corrected the frontend skeleton: the router's only route pointed back at `App.vue` with no `<RouterView>`; now `App.vue` is the shell and `HomeView` is a real route.
- Dev-mode check (no Docker): FastAPI + Vite dev server started on the host and the UI loaded in the in-app browser.

## H15. Baseline chatbot makes TWO LLM calls per question (not one)
- The report/paper describe retrieve-then-generate; the actual baseline flow (`chat_core.py` + `rag_system.py`) is: (1) an LLM call that *summarises the retrieved relation list* into a paragraph, then (2) a second LLM call that answers using that summary inside the big AMD RESEARCH ASSISTANT prompt (8 principles + checklist).
- **Impact:** latency/token cost per question is 2x what a naive reading suggests; Task 5/9 token-cost accounting must count both calls.
- **Action (Task 2):** ported faithfully — `pipeline.answer()` performs both calls through the same provider.

## H16. Baseline acronym map exists in TWO different sizes
- `rag_system.py` (chat path) expands 13 acronyms; `disambiguation/disambiguation.py` (loading path) has a 16-entry `synonyms_map` (adds `namd`, `neovascular amd`). The paper says "15 entries".
- **Impact:** minor; but quoting "~15" in the report should cite the 13-entry chat map as the operative one.
- **Action (Task 2):** the pipeline ports the 13-entry chat map (`ACRONYMS` in `pipeline.py`); the loader ports the 16-entry map (kg_cleaning). Both sizes documented here.

## H17. Baseline relation limits: 100 pairwise / 50 per entity — prompt size balloons
- `retrieve_pairwise_relations` fetches up to 100 relations and `retrieve_individual_relations` up to 50 *per uncovered entity*; with ~20 BM25 entity hits a single question can assemble 150-240 numbered relations into the summary prompt (observed: 240 for the smoking question).
- **Impact:** with Ollama llama3.2:3b this is a multi-thousand-token prompt per call (x2 calls, see H15). Cost metric in Task 9 must report tokens per question measured, not estimated.
- **Action (Task 2):** kept the baseline limits faithfully (they define the reproduced behaviour); no truncation added.

## H18. Weaviate chat path is NOT the GraphDB path
- In the baseline, the chatbot's relations (and provenance, via `hasPublication`) come out of **Weaviate** (Entity/Relation/Publication collections with cross-references); GraphDB only serves the graph-explorer UI. The project report instead describes GraphDB as the chatbot's RDF store.
- **Impact:** "reproduce the baseline" and "faithful to the report's architecture" pull in slightly different directions.
- **Action (Task 2):** pipeline retrieves relations from the KG store (GraphDB/rdflib per the report's architecture) and entities via Weaviate/BM25 — both store adapters implement the same interface; the Weaviate Relation-collection path (`scripts/load_weaviate.py`) is provided too so either backend can be selected on the laptop.

## H19. The paper's accuracy numbers are NOT recomputable from the shipped CSVs for 5 of 8 models — CONFIRMED, cause identified
- The paper (IEEE Access vol. 13, 2025, Table 1 p. 210635 + narrative) reports baseline/RAG accuracies for 8 models. Recomputing from the shipped per-question CSVs (`data/benchmark/per_model/`, checksum-identical to the baseline's committed `data/` copies) reproduces the paper **exactly** for LLama3.2-3B (all 8 quoted values), SmolLM3-3B (78.3/85.1 overall; 95.6/78.2 1-hop TF) and Qwen3-3B (89.1/84.0 to rounding) — and diverges for **Mistral-7B (+6.05pp baseline overall), Mixtral-8x7B (−3.29pp RAG), LLama3.1-8B (+4.65/+6.50pp), LLama3.3-70B (+5.80/+6.45pp)**, plus Mistral-7B 2-hop MCQ baseline **+16.6pp** (61.6% vs the paper's 45.0%).
- Cause found in the baseline's own committed notebook (`overall_evaluation_verified.ipynb`, executed outputs included): its `csv_paths` point to **`<model>/verified/data/*.csv` — a post-verification revision that was NEVER committed** — for exactly those 5 folders, and to the committed `<model>/data/*.csv` for the others. The split is perfect: committed-CSV models reproduce notebook + paper; `verified/`-revision models diverge (GPT-5-mini and Mistral-7B land inside ±2pp by coincidence).
- **Impact:** the accuracy table in the user's report must be quoted as "recomputed from the shipped CSVs" and must not claim to confirm the paper's 5-model numbers. Task 5/9 must not tune anything against the paper's cell values.
- **Action (Task 3):** `scripts/verify_accuracy.py` recomputes everything, flags per spec, and `tests/test_verify_accuracy.py` guards the divergence pattern (if the baseline ever commits the `verified/` revisions and the data is re-synced, the guard test fails and forces a re-review).

## H20. Model-set drift: paper 8, committed notebook 9, repo ships 11
- Paper Table 1: LLama3.2-3B, LLama3.1-8B, LLama3.3-70B, Mistral-7B, Mixtral-8x7B, GPT-5-mini, Qwen3-3B, SmolLM3-3B — **no Gemma**.
- The committed executed notebook analyses 9 models: the three Gemma folders (Gemma-1B/4B/12B) instead of Qwen3-3B/SmolLM3-3B. The repo ships 11 folders (union of both).
- Per-cell reference numbers exist in the paper for only **7 of the 32 cells**; the rest can only be checked via Table 1 overall averages. The three Gemma folders are evaluated and reported in section E of the Task 3 output but are absent from the paper.
- **Action:** Task 3 verifies all 11 folders, treats Gemma as notebook-only evidence, and fixes the folder→paper-name mapping (LLama-3B = Llama 3.2-3B, LLama-8B = Llama 3.1-8B, LLama-70B = Llama 3.3-70B, Mistral-8x7B = Mixtral-8x7B) in the script constants.

## H21. The paper quotes some per-cell numbers at integer precision
- Narrative: "an increase in accuracy from 61% to 69%" for LLama3.2-3B 2-hop MCQ — the shipped data gives 61.4% → 69.4%. Consistent with rounding, NOT a discrepancy; quoting rules must respect each number's printed precision (0.1pp vs 1pp).
- **Action:** `PAPER_NARRATIVE` in verify_accuracy.py carries a `precision` field per quote; the ±0.02 flag uses the fraction threshold as specified, while "verified exactly" requires matching within the printed precision. 

## Verification log (Task 2)
- Graph build executed on the real shipped data (sandbox, Python 3.12 + rdflib 7.1.x): raw 12,712 → cleaned **12,245** (hard checks pass: 12 entity types, 8 relation types, 12,245/12,245 with `pub_id`); rdflib graph = 69,708 triples (incl. 103 ontology triples); 7,313 unique entities.
- Pipeline acceptance (mock provider, dev store): 3 AMD questions answered; e.g. "Does smoking increase the risk of AMD?" -> 240 relations used, 240 citations, first citation `smoking --cause--> age-related macular degeneration (NCT00342251)`; latency 15-380 ms (first question includes spaCy model load).
- pytest: 43 passed (cleaning rules incl. majority-vote typing; build integrity incl. rdflib provenance coverage = 1.0; BM25 + mocked Weaviate client; pipeline citations vs KG records; injection rejection; ollama/groq clients against mocked HTTP).
- Frontend: `vite build` + `vue-tsc` type-check pass; ChatView added at `/chat`.
- Dev-mode API check: `uvicorn main_api:app` + `POST /api/chat` returns answer+citations+meta; `/api/health` reports kg built (12,245) + modes.
- UNVERIFIED-HERE (laptop-only): `docker compose up` 4-service boot, `build_graph.py --target graphdb` upload, `load_weaviate.py` ingest, real Ollama/Groq answers.

## Verification log (Task 3)
- `scripts/verify_accuracy.py` executed on the real CSVs: 44 cells, **21,994 valid questions** (22,000 − 6 NaN pairs); the 9-model subset total matches the notebook's committed 17,994 exactly, proving identical data + NaN handling.
- All 44 CSVs md5-checked against `AlexLecu/LLMKGraph` @ `d886479` (`backend/evaluation/evaluation_notebooks/evaluation_results/<model>/data/`) — **identical**.
- vs paper Table 1 (16 comparisons): 6 exact to the paper's 0.1pp rounding, 4 inside ±2pp, **6 flagged** (all in the 4 `verified/`-revision models). vs paper narrative (14 comparisons): 12 match (6 exactly), **2 flagged** (Mistral-7B 2-hop MCQ). Full tables: `data/benchmark/accuracy_verification.md` + `.json`.
- Formula cross-check vs the notebook's executed TABLE 1: ≤0.07pp for all 4 committed-CSV models — the ported metric is provably the baseline's own.
- pytest: **64 passed** (43 Task 2 + 21 Task 3). pandas in the venv required a pin to 2.2.3 — pandas 3.1.2 resolved by the `>=2.2,<4` range and installed broken (empty namespace package); revisit that range before the laptop install.
- Artifacts committed: `data/benchmark/accuracy_verification.{md,json}` (generated, re-runnable in ~2 s).
