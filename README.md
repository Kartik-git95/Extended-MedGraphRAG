# Hybrid KG-RAG — Multi-Disease Ophthalmology QA (Phase 1)

> **Extended MedGraphRAG with Per-Claim Verification and Calibrated Abstention for Multi-Disease Ophthalmology**
> Final-year B.Tech project. Phase 1 = baseline reproduction + hybrid retrieval; Phase 2 (per-claim verification, calibrated abstention) is separate.

Hybrid knowledge-graph RAG over **5 eye diseases** (AMD, Diabetic Retinopathy, Glaucoma,
Cataract, Retinitis Pigmentosa):

- **LLMKGraph backend** (reproduced from `AlexLecu/LLMKGraph`, IEEE Access 2025): CausalAMD
  graph in GraphDB 10.8 with per-relation `prov:wasDerivedFrom` provenance + Weaviate 1.28 BM25
  entity search (vectorizer off).
- **SPOKE backend** (UCSF): disease-neighbourhood expansion, disk-cached for offline use.
- **Hybrid retrieval**: disease router (TF-IDF + LogisticRegression) picks the backend;
  cross-disease questions query both and merge with source tags (`llmkgraph` / `spoke`).

Phase 1 = baseline reproduction + hybrid retrieval. Phase 2 (separate) = per-claim
verification, abstention, calibration.

## Quick start

### 0. Prerequisites (this machine)
- **Docker Desktop** (not installed here yet): `winget install Docker.DockerDesktop`,
  then start it and make sure WSL2 backend is enabled (an Ubuntu distro already exists).
- **Ollama** (local LLM, offline mode): `winget install Ollama.Ollama`, then
  `ollama pull llama3.2:3b` (or `ollama pull smollm3:3b` and set `LLM_MODEL=smollm3:3b`).
- Python 3.11 (already present) only needed for scripts/tests outside Docker.

### 1. Configure
```bash
cp .env.example .env
# edit .env: set LLM_PROVIDER=ollama (offline) or =groq + GROQ_API_KEY (online free tier)
```

### 2. Start the 4-service stack
```bash
docker compose up --build
```
| Service | URL | What it is |
|---|---|---|
| **Frontend (Vue 3 + Vite + TS)** | **http://localhost:5173** | chat UI |
| Chat/hybrid API (FastAPI) | http://localhost:8000/api/health | pipeline API |
| Graph-admin API (Flask) | http://localhost:5555/api/health | GraphDB stats/search |
| GraphDB Workbench | http://localhost:7200 | RDF store (accept the EULA on first open if shown) |
| Weaviate | http://localhost:8080/v1/.well-known/ready | BM25 entity search (**8080 is Weaviate's port, not the UI's**) |

> Nothing is served until you start it. After `docker compose up`, the UI is at
> http://localhost:5173 — building the frontend (`npm run build`) alone starts no server.

### Run without Docker (dev mode — works end-to-end now)
The chat pipeline runs natively with the **dev-mode store**: the whole CausalAMD graph in an
in-process rdflib store + a local BM25 index (artifacts from `scripts/build_graph.py`), so chat
works even with GraphDB/Weaviate down (they show as down in the status panel — that's fine).
```bash
# build the KG artifacts once (~2 s, writes data/kg_build/)
.venv/Scripts/python.exe scripts/build_graph.py

# terminal 1 - chat API on :8000  (LLM_PROVIDER=mock needs no Ollama: deterministic stub)
#   Windows:  .venv/Scripts/python.exe -m uvicorn main_api:app --port 8000 --app-dir backend
#   Linux:    (.venv/bin/python -m uvicorn main_api:app --port 8000 --app-dir backend)
# terminal 2 - frontend dev server on :5173 (proxies /api -> :8000)
cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
```
Set `LLM_PROVIDER=ollama` (or `groq` + key) in `.env` for real generated answers; `mock` is
the offline deterministic provider used by tests.

### 3. Build the AMD knowledge graph (Task 2 — done, re-runnable)
```bash
# dev artifacts (rdflib store + BM25 index -> data/kg_build/): ~2 s
.venv/Scripts/python.exe scripts/build_graph.py

# production, after docker compose up (GraphDB repo amd_hybrid + Weaviate collections):
.venv/Scripts/python.exe scripts/build_graph.py --target graphdb   # ontology + 12,245 relations
.venv/Scripts/python.exe scripts/load_weaviate.py --reset         # Entity/Relation/Publication
```
Hard checks are enforced: the build **fails** unless the cleaned graph is exactly
12,245 relations / 12 entity types / 8 relation types / 100% provenance.

### 4. Chat (Task 2 — live)
Open http://localhost:5173/#/chat (or the Chat link on the home page) and ask e.g.
*"Does smoking increase the risk of AMD?"* — the answer arrives with citations
(one per retrieved relation, each with its publication id and source tag), attached
programmatically by the pipeline, never by the LLM.

### 5. Verify + coverage scripts
```bash
python scripts/verify_accuracy.py    # Task 3: 32-cell accuracy table + flags
python scripts/spoke_coverage.py     # Task 4: SPOKE coverage for the 5 diseases (cached)
python scripts/doctor.py             # environment/service diagnostics
```

### 6. Tests
```bash
.venv/Scripts/python.exe -m pytest tests/ -q
```

## Layout
```
backend/            FastAPI chat API + Flask graph API + pipeline modules (Tasks 2/5)
frontend/           Vue 3 + Vite + TypeScript chat UI
scripts/            build_graph.py (Task 2, hard checks), load_weaviate.py (Task 2, docker path),
                    verify_accuracy.py (Task 3), spoke_coverage.py (Task 4), doctor.py
data/               real public data copied from the baseline repo (see REPRODUCTION_NOTES)
  ontology/         CausalAMD_ont.rdf (15 classes, 13 object properties) + legacy amd_repo
  relations/        DeepSeek V3 ct(1,414) + pubs(11,298) = 12,245 cleaned relations w/ provenance
  kg_build/         built artifacts: kg.jsonl, entities.json, kg.trig, build_summary.json
  benchmark/        grok_evaluation_datasets (incl. verified/) + 11 per-model CSV result sets
tests/              pytest (cleaning, build integrity, BM25, pipeline citations, providers, stores)
baseline/LLMKGraph  cloned baseline (reference only; git-ignored)
REPRODUCTION_NOTES.md  every reproducibility hazard found (append-only)
```

## Offline mode
- LLM: Ollama on the host (`LLM_PROVIDER=ollama`).
- SPOKE: every API response is cached under `scripts/spoke_cache/`; repeat queries are
  served from disk without network.
- After `build_graph.py` has run once (GraphDB + Weaviate volumes populated) the stack
  answers with the internet disconnected.

## Real vs. sample (honesty table)
| Component | Status |
|---|---|
| Relations (12,245), ontology, benchmark, per-model CSVs | **REAL** (copied from baseline repo) |
| Graph build + hard checks (12,245/12/8/100%), rdflib store, local BM25, spaCy analysis, prompt pipeline, citation attachment | **REAL — built and executed in this build env on the real data** (43 pytest cases, 3 acceptance questions) |
| Chat answers (mock provider) | **REAL pipeline**, deterministic LLM stub — the answer text is canned, the citations are real KG records |
| `docker compose up` 4-service boot, GraphDB/Weaviate upload, real Ollama/Groq text | written + statically validated + unit-tested with mocked HTTP; **first live run happens on your laptop** |

See [REPRODUCTION_NOTES.md](REPRODUCTION_NOTES.md) for all hazards (ontology size mismatch,
wrong README data path, unpinned deps, GraphDB EULA, SPOKE DNS workaround, ...).

## License & acknowledgements

- Code: MIT (see [LICENSE](LICENSE)).
- Built on the MIT-licensed baseline **[LLMKGraph](https://github.com/AlexLecu/LLMKGraph)**
  (Lecu, Groza & Hawizy, *IEEE Access* 13, 210624–210639, 2025, DOI 10.1109/ACCESS.2025.3643370) —
  the CausalAMD relations, ontology, benchmark and per-model evaluation CSVs under `data/` come
  from that repository and are reused for research use with attribution; the source abstracts and
  clinical-trial texts remain subject to their publishers' terms.
- SPOKE is hosted by UCSF (spoke.rbvi.ucsf.edu); all SPOKE responses are cached locally and reused.
