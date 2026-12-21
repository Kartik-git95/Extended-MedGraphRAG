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

### Run without Docker (dev mode — what works on a machine with no Docker engine)
The UI and both APIs run directly on the host; GraphDB/Weaviate still need containers, so the
status panel will show them as down and chat is unavailable until Task 2 + Docker.
```bash
# terminal 1 - chat API on :8000
.venv/Scripts/python.exe -m uvicorn main_api:app --port 8000 --app-dir backend
# terminal 2 - frontend dev server on :5173 (proxies /api -> :8000)
cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
```

### 3. Build the AMD knowledge graph (Task 2 script)
```bash
.venv/Scripts/python.exe scripts/build_graph.py --both   # GraphDB + Weaviate
```
(Or `python scripts/build_graph.py --both` from any activated Python 3.11 venv —
see `scripts/setup_venv.sh` to create one from `requirements.lock.txt`.)

### 4. Verify + coverage scripts
```bash
python scripts/verify_accuracy.py    # Task 3: 32-cell accuracy table + flags
python scripts/spoke_coverage.py     # Task 4: SPOKE coverage for the 5 diseases (cached)
python scripts/doctor.py             # environment/service diagnostics
```

### 5. Tests
```bash
.venv/Scripts/python.exe -m pytest tests/ -q
```

## Layout
```
backend/            FastAPI chat API + Flask graph API + pipeline modules (Tasks 2/5)
frontend/           Vue 3 + Vite + TypeScript chat UI
scripts/            build_graph.py, verify_accuracy.py, spoke_coverage.py, doctor.py
data/               real public data copied from the baseline repo (see REPRODUCTION_NOTES)
  ontology/         CausalAMD_ont.rdf (15 classes, 13 object properties) + legacy amd_repo
  relations/        DeepSeek V3 ct(1,414) + pubs(11,298) = 12,245 cleaned relations w/ provenance
  benchmark/        grok_evaluation_datasets (incl. verified/) + 11 per-model CSV result sets
tests/              pytest (router, backends, cache, merge)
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
| Graph build, BM25 ingest, spaCy analysis, LLM dispatch, SPOKE client + cache | **REAL code**, runs against real services |
| `docker compose up` 4-service boot | written + statically validated; **unverified in this build env (no Docker)** — first real run happens on your laptop |
| Chat answers | placeholder 501 until Task 2 lands |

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
