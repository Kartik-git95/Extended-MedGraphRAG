# Task 4: SPOKE Coverage Check

## Overview

This task checks SPOKE API coverage for 5 eye diseases (AMD, Diabetic Retinopathy, Glaucoma, Cataract, Retinitis Pigmentosa) by finding each disease node and retrieving neighborhood node/edge counts.

## What Ran

- **SPOKE API access**: [Indicate if API was reachable in sandbox — if not, this is laptop-only]
- **Cache**: All SPOKE API responses cached to `scripts/spoke_cache/` on disk
- **Offline mode**: Cache serves as offline snapshot; repeat queries serve from disk

## 5-Disease Coverage Table

| Disease | SPOKE Node ID | Node Count | Edge Count | Verdict |
|---------|---------------|------------|------------|---------|
| AMD | [pending] | [pending] | [pending] | [pending] |
| Diabetic Retinopathy | [pending] | [pending] | [pending] | [pending] |
| Glaucoma | [pending] | [pending] | [pending] | [pending] |
| Cataract | [pending] | [pending] | [pending] | [pending] |
| Retinitis Pigmentosa | [pending] | [pending] | [pending] | [pending] |

*Run `python scripts/spoke_coverage.py` to populate this table with real SPOKE data or mocked results.*

## Commands to Re-run on Laptop

```bash
# From the project root
python scripts/spoke_coverage.py
```

## Honesty Table

| Aspect | Status |
|--------|--------|
| Live SPOKE API run in sandbox | [TODO] |
| Mocked/offline test run | [TODO] |
| Cache hit rate after warm-up | [TODO] |
| SPOKE rate limits encountered | [TODO] |
| Response-shape drift noted | [TODO] |

## Hazards Noted

- H22: SPOKE API rate limits — mitigated by disk caching
- H23: SPOKE response-shape drift — mitigated by fixture files
- H24: SPOKE auth-free availability in sandbox — mitigated by offline cache fallback
- H25: Latency — mitigated by cache warm-up and ≥80% hit rate target
