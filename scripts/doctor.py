#!/usr/bin/env python
"""Environment doctor: verifies everything Task 1 promises, without Docker.

Usage:  python scripts/doctor.py            (pass -v for detail on every check)

Exit codes: 0 = all PASS/WARN, 1 = at least one FAIL.
WARN = degraded but usable (e.g. services not started yet, missing optional key).
"""
from __future__ import annotations

import socket
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
results: list[tuple[str, str, str]] = []  # (status, name, detail)


def check(name: str, ok: bool, detail: str = "", warn_only: bool = False) -> None:
    status = PASS if ok else (WARN if warn_only else FAIL)
    results.append((status, name, detail))


def tcp(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with closing(socket.create_connection((host, port), timeout=timeout)):
            return True
    except OSError:
        return False


def main() -> int:
    # --- python version ------------------------------------------------------
    v = sys.version_info
    check("python 3.11.x", v.major == 3 and v.minor == 11, f"found {v.major}.{v.minor}.{v.micro}")

    # --- key packages importable --------------------------------------------
    missing: list[str] = []
    try:
        import fastapi, flask, sklearn, rdflib, spacy, weaviate, openai, ollama, pandas, pytest  # noqa: F401
        import en_core_web_sm  # noqa: F401
    except ImportError as exc:
        missing.append(str(exc))
    check("backend packages import", not missing, "; ".join(missing) or
          f"fastapi {__import__('fastapi').__version__}, weaviate-client {__import__('weaviate').__version__}")

    # --- spaCy model actually loads and analyses ----------------------------
    try:
        nlp = __import__("en_core_web_sm").load()
        chunks = [c.text for c in nlp("What are the risk factors for age-related macular degeneration?").noun_chunks]
        check("spaCy en_core_web_sm analysis", len(chunks) >= 2, f"noun_chunks={chunks}")
    except Exception as exc:  # noqa: BLE001
        check("spaCy en_core_web_sm analysis", False, str(exc))

    # --- project files -------------------------------------------------------
    required = [
        "docker-compose.yml", ".env.example", "README.md", "REPRODUCTION_NOTES.md",
        "requirements.lock.txt", "backend/main_api.py", "backend/graph_api.py",
        "backend/Dockerfile", "backend/start.sh",
        "frontend/package.json", "frontend/Dockerfile", "frontend/nginx.conf",
        "data/ontology/CausalAMD_ont.rdf",
        "data/relations/Deepseek_V3_Relations_pubs.json",
        "data/relations/Deepseek_V3_Relations_ct.json",
        "data/benchmark/grok_evaluation_datasets/verified/1_Hop_MCQ_Questions.json",
        "data/benchmark/per_model/SmolLM3-3B/1hop_true_and_false.csv",
    ]
    absent = [f for f in required if not (ROOT / f).exists()]
    check("project files present", not absent, f"missing: {absent}" if absent else f"{len(required)} checked")

    # --- env -----------------------------------------------------------------
    env_path = ROOT / ".env"
    check(".env exists (copied from .env.example)", env_path.exists(),
          "cp .env.example .env" if not env_path.exists() else "", warn_only=True)
    env: dict[str, str] = {}
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, val = line.split("=", 1)
                env[k.strip()] = val.strip()
    provider = env.get("LLM_PROVIDER", "ollama")
    groq_key = env.get("GROQ_API_KEY", "")
    check("LLM provider configured",
          (provider == "ollama") or (provider == "groq" and bool(groq_key)),
          f"LLM_PROVIDER={provider}" + ("" if provider == "ollama" else
          (" with GROQ_API_KEY set" if groq_key else " but GROQ_API_KEY empty")), warn_only=True)

    # --- services (informational; docker compose up starts them) -------------
    for name, host, port in [
        ("graphdb :7200", "localhost", 7200),
        ("weaviate :8080", "localhost", 8080),
        ("ollama :11434", "localhost", 11434),
        ("chat api :8000", "localhost", 8000),
    ]:
        check(f"service {name}", tcp(host, port), "not running (start: docker compose up)", warn_only=True)

    # --- SPOKE DNS (Task 4 hazard) -------------------------------------------
    try:
        ip = socket.gethostbyname("spoke.rbvi.ucsf.edu")
        check("SPOKE DNS resolves", True, f"spoke.rbvi.ucsf.edu -> {ip}")
    except OSError:
        check("SPOKE DNS resolves", False,
              "unresolvable by this machine's resolver: set SPOKE_IP_OVERRIDE=169.230.27.11 "
              "(see REPRODUCTION_NOTES.md H10); scripts fall back to that IP automatically",
              warn_only=True)

    width = max(len(n) for _, n, _ in results)
    for status, name, detail in results:
        marker = {"PASS": "[PASS]", "WARN": "[WARN]", "FAIL": "[FAIL]"}[status]
        print(f"{marker} {name:<{width}}  {detail}")
    fails = sum(1 for s, _, _ in results if s == FAIL)
    warns = sum(1 for s, _, _ in results if s == WARN)
    print(f"\n{len(results)} checks: {fails} FAIL, {warns} WARN, {len(results) - fails - warns} PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
