"""Central configuration, driven entirely by environment variables.

Works in three contexts without code changes:
  - inside docker compose  (GRAPHDB_URL=http://graphdb:7200, WEAVIATE_HOST=weaviate)
  - scripts on the host    (defaults point at localhost ports)
  - pytest                 (no services needed; modules take injected clients)

Every value has a safe default so `import config` never fails.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# .env lives at the repo root (one level above backend/ when run from source,
# and at /app when running in the container).
load_dotenv()
_ROOT = Path(__file__).resolve().parent.parent


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # --- knowledge graph backends -------------------------------------------
    graphdb_url: str = os.getenv("GRAPHDB_URL", "http://localhost:7200").rstrip("/")
    graphdb_repo: str = os.getenv("GRAPHDB_REPO", "amd_hybrid")

    weaviate_host: str = os.getenv("WEAVIATE_HOST", "localhost")
    weaviate_http_port: int = _int("WEAVIATE_HTTP_PORT", 8080)
    weaviate_grpc_port: int = _int("WEAVIATE_GRPC_PORT", 50051)

    # --- Task 2 store / search / provider switches -------------------------
    # "graphdb" | "rdflib": production RDF store vs dev in-process store
    kg_store: str = os.getenv("KG_STORE", "rdflib").strip().lower()
    # "weaviate" | "bm25_local": production BM25 service vs dev local index
    entity_search: str = os.getenv("ENTITY_SEARCH", "bm25_local").strip().lower()
    # artifacts written by scripts/build_graph.py (both modes read them)
    kg_build_dir: Path = field(default_factory=lambda: Path())

    # --- LLM: one switch, three providers -------------------------------------
    # "mock" -> deterministic stub (sandbox/pytest); "ollama" -> local/offline;
    # "groq" -> Groq free tier (OpenAI-compatible)
    llm_provider: str = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
    ollama_host: str = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    llm_model: str = os.getenv("LLM_MODEL", "llama3.2:3b").strip()
    groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
    groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip()

    # --- SPOKE ---------------------------------------------------------------
    spoke_base_url: str = os.getenv("SPOKE_BASE_URL", "https://spoke.rbvi.ucsf.edu").rstrip("/")
    # Raise if your resolver cannot resolve spoke.rbvi.ucsf.edu (see
    # REPRODUCTION_NOTES.md); the client then pins this IP via --resolve.
    spoke_ip_override: str = os.getenv("SPOKE_IP_OVERRIDE", "").strip()
    spoke_cache_dir: Path = Path(os.getenv("SPOKE_CACHE_DIR", str(_ROOT / "scripts" / "spoke_cache")))
    spoke_timeout: int = _int("SPOKE_TIMEOUT", 60)
    spoke_max_retries: int = _int("SPOKE_MAX_RETRIES", 5)

    # --- disease router ------------------------------------------------------
    router_confidence_threshold: float = _float("ROUTER_CONFIDENCE_THRESHOLD", 0.55)

    # --- retrieval -----------------------------------------------------------
    bm25_top_k: int = _int("BM25_TOP_K", 5)
    spoke_neighbor_hops: int = _int("SPOKE_NEIGHBOR_HOPS", 1)
    hybrid_max_relations: int = _int("HYBRID_MAX_RELATIONS", 30)

    # --- data files ----------------------------------------------------------
    data_dir: Path = Path(os.getenv("DATA_DIR", str(_ROOT / "data")))
    ontology_file: Path = field(default_factory=lambda: Path())
    relations_files: tuple[str, ...] = (
        "relations/Deepseek_V3_Relations_ct.json",
        "relations/Deepseek_V3_Relations_pubs.json",
    )

    @property
    def weaviate_url(self) -> str:
        return f"http://{self.weaviate_host}:{self.weaviate_http_port}"

    @property
    def llm(self) -> dict:
        """Resolved LLM settings for whichever provider is selected."""
        if self.llm_provider == "mock":
            return {"provider": "mock", "model": "mock-deterministic"}
        if self.llm_provider == "groq":
            if not self.groq_api_key:
                raise ValueError("LLM_PROVIDER=groq but GROQ_API_KEY is not set (see .env.example)")
            return {
                "provider": "groq",
                "model": self.groq_model,
                "base_url": self.groq_base_url,
                "api_key": self.groq_api_key,
            }
        return {"provider": "ollama", "model": self.llm_model, "base_url": self.ollama_host}

    def __post_init__(self) -> None:
        # frozen dataclass: fix the field defaults that need self
        object.__setattr__(self, "ontology_file", self.data_dir / "ontology" / "CausalAMD_ont.rdf")
        object.__setattr__(self, "kg_build_dir", self.data_dir / "kg_build")
        self.spoke_cache_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
