# REPRODUCTION NOTES — KG-RAG Phase 1

**Status**: Append-only hazard log. Every hazard gets an H-number + one-line impact + action.

| H# | Impact | Action |
|----|--------|--------|
| H1 | — | — |
| H2 | — | — |
| H3 | — | — |
| H4 | — | — |
| H5 | GraphDB 10.8 Free may need a one-time EULA accept in the Workbench (:7200) before REST/SPARQL respond; /rest/repositories is polled with retries. | Ensure EULA acceptance step in setup; add retry logic with backoff. |
| H6 | — | — |
| H7 | — | — |
| H8 | — | — |
| H9 | — | — |
| H10 | — | — |
| H11 | — | — |
| H12 | — | — |
| H13 | — | — |
| H14 | — | — |
| H15 | — | — |
| H16 | Baseline chat path reads relations from Weaviate, while report describes GraphDB as RDF store. Task 2 resolved this with store adapters behind one interface; Task 5's unified backend must keep that property. | Verify unified backend preserves adapter pattern so both GraphDB and Weaviate are accessible through one interface. |
| H17 | Relation limits (100 pairwise / 50 per entity) make prompts large — keep any Task 5 merged-prompt assembly honest about token counts; never truncate silently. | Document token budget per prompt; enforce limits in prompt assembly; surface warnings when approaching limits. |
| H18 | Baseline's chat path reads relations from Weaviate, while project report describes GraphDB as the chatbot's RDF store. Task 2 resolved this with store adapters behind one interface; Task 5's unified backend must keep that property. | Same as H16 — ensure unified backend preserves the adapter pattern. |
| H19 | — | — |
| H20 | — | — |
| H21 | — | — |
| H22 | **SPOKE API rate limits**: The SPOKE API may have rate limiting that could block repeated queries during Tasks 4 and 5. Cache every response to disk (scripts/spoke_cache/) so repeat queries serve from disk instead of calling the API. | Implement disk caching in scripts/spoke_cache_lib.py; use cache in Task 5 backends; add exponential backoff with jitter for 429/5xx responses. |
| H23 | **SPOKE response-shape drift**: The SPOKE API response format may differ from documented shapes, especially for less common diseases. Synthesize cached fixture files from documented response shapes so downstream Task 5 code and tests can run offline. | Create fixture files for all 5 diseases from SPOKE API documented response shapes; add unit tests with requests-mock that validate response parsing. |
| H24 | **SPOKE auth-free availability**: The SPOKE API may require network access that is unavailable in the sandbox. Offline mode must work with disk cache only. | Design all backends to fall back to cache when network is unavailable; test with no-network scenario; mark degraded responses in meta. |
| H25 | **Latency**: SPOKE API calls may be slow; disk cache warm-up is essential for acceptable performance. | Measure cache hit rate after warm-up; target ≥80% hit rate on repeated 50-query stream; optimize cache key stability. |
| H26 | **Disease router confidence threshold**: The TF-IDF + LogisticRegression router uses τ = 0.35 default; if max(p) < τ, fan-out to ALL 5 backends. Wrong threshold could cause unnecessary fan-out or missed routing. | Calibrate threshold on labeled set; make configurable via env ROUTER_THRESHOLD; evaluate accuracy + macro-F1 on held-out split. |
| H27 | **Synonym/acronym coverage**: The router needs ~75 entries covering AMD, DR (DM/DP), RP, PSC/nuclear cataract, glaucoma subtypes (POAG/NTG/PACG/OA). Missing entries could cause routing failures. | Extend acronym maps from Task 2 (13-entry chat map + 16-entry loader map) to ~75 with real clinical synonyms; keep data-driven (dict or small YAML/JSON); cover with tests. |
| H28 | **Dedup order-determinism**: Merged result list must deduplicate on subject-predicate-object and keep LLMKG copy with provenance, mark also_in: spoke. Dedup must be sorted per Task 2 review lesson. | Implement sorted, deterministic dedup on (subject, predicate, object) tuple; keep LLMKG copy; mark also_in: spoke for SPOKE entries. |
| H29 | **Cross-disease parallel fan-out**: For cross-disease questions, must query ALL routed diseases in parallel (threads or asyncio), merge, rank, and cap totals to H17 limits. Keep citation numbering stable & sorted. | Implement parallel query execution; merge with documented rank formula; enforce H17 caps; test with cross-disease questions like "Do AMD and glaucoma share genetic risk factors?". |
| H30 | **Citation numbering stability**: Citation numbers must remain stable and sorted across merged results from multiple backends. | Test that repeated calls produce identical lists with same citation numbers; use hash-seed robustness like Task 2. |
| H31 | **Unified kg_backends protocol**: The KGBackend ABC must have find_disease(name), neighbors(disease, limits), and health() methods. Both LLMKGBackend and SpokeBackend must implement it with source tags. | Define protocol/ABC; implement LLMKGBackend wrapping kg_store + entity_search; implement SpokeBackend wrapping SPOKE API through Task 4 cache; ensure every relation tagged with source: "llmkgraph" | "spoke". |
| H32 | **Warm cache hit rate**: After warm-up, SPOKE cache must achieve ≥80% hit rate on repeated 50-query stream. | Measure hit rate in tests with synthetic query stream; optimize cache key stability and TTL; invalidate only on explicit invalidation. |
| H33 | **Exponential backoff with jitter**: On SPOKE rate-limits (429/5xx), must use 0.5s → 1s → 2s → 4s, max 4 tries, then fall back to cache (possibly stale) and mark degraded in response meta. | Implement backoff with jitter; test against mocked clock; verify fallback to cache and degraded flag after 4 tries. |

*Append only — do not remove or reorder existing entries.*
