#!/usr/bin/env python
"""Static validation of docker-compose.yml + Dockerfiles (no Docker needed).

Checks the four required services, image tags, BM25 env, volume paths (10.x
GraphDB layout), healthcheck, depends_on wiring, and that every file the
Dockerfiles COPY actually exists. Complements (does not replace) a real
`docker compose config` on a machine with Docker.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
results: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    results.append((ok, name, detail))


def main() -> int:
    compose_path = ROOT / "docker-compose.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose.get("services", {})

    check(set(services) == {"graphdb", "weaviate", "backend", "frontend"},
          "exactly the 4 required services", f"found: {sorted(services)}")

    g = services.get("graphdb", {})
    check(g.get("image") == "ontotext/graphdb:10.8.0", "graphdb image tag 10.8.0", str(g.get("image")))
    check("7200:7200" in g.get("ports", []), "graphdb port 7200 mapped")
    check("/opt/graphdb/home/data" in str(g.get("volumes", [])),
          "graphdb volume at pre-12 layout /opt/graphdb/home/data")
    hc = g.get("healthcheck", {})
    check("curl" in str(hc.get("test", "")), "graphdb healthcheck uses curl (present in 10.x image)")

    w = services.get("weaviate", {})
    check(w.get("image", "").endswith("weaviate:1.28.2"), "weaviate image 1.28.2", str(w.get("image")))
    env = w.get("environment", {})
    check(env.get("DEFAULT_VECTORIZER_MODULE") == "none", "weaviate vectorizer OFF (BM25 only)")
    check(env.get("ENABLE_MODULES") == "", "weaviate ENABLE_MODULES empty")
    check("8080:8080" in w.get("ports", []), "weaviate http port mapped")

    b = services.get("backend", {})
    check(b.get("build", {}).get("dockerfile") == "backend/Dockerfile", "backend built from backend/Dockerfile")
    benv = b.get("environment", {})
    check("LLM_PROVIDER" in benv, "backend gets LLM_PROVIDER switch")
    check("GROQ_API_KEY" in benv, "backend gets GROQ_API_KEY passthrough")
    check("GRAPHDB_URL" in benv and "graphdb" in str(benv.get("GRAPHDB_URL")), "backend points at graphdb service")
    check("host.docker.internal:host-gateway" in b.get("extra_hosts", []),
          "backend maps host.docker.internal (Ollama on host, Linux too)")
    deps = b.get("depends_on", {})
    check(deps.get("graphdb", {}).get("condition") == "service_healthy",
          "backend waits for graphdb health")

    f = services.get("frontend", {})
    check(f.get("build", {}).get("dockerfile") == "Dockerfile", "frontend built from frontend/Dockerfile")
    check(f.get("build", {}).get("context") == "./frontend", "frontend context is ./frontend")
    check("5173:5173" in f.get("ports", []), "frontend mapped on 5173 (not Weaviate's 8080)")

    # A host port may be published by only ONE service; docker refuses duplicates at `up`.
    # (The first draft of this compose file bound 8080 twice — weaviate AND frontend.)
    owner: dict[str, str] = {}
    clashes: list[str] = []
    for name, svc in services.items():
        for mapping in svc.get("ports") or []:
            host_port = str(mapping).split(":")[0]
            if host_port in owner:
                clashes.append(f"{host_port} -> {owner[host_port]} + {name}")
            owner[host_port] = name
    check(not clashes, "no host port bound by two services", "; ".join(clashes))
    # nginx must listen on the container port compose publishes.
    nginx_listen = {
        line.split()[1].rstrip(";")
        for line in (ROOT / "frontend/nginx.conf").read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("listen ")
    }
    published = {str(m).split(":")[1] for m in f.get("ports") or []}
    check(published <= nginx_listen, "nginx listens on the published container port",
          f"nginx={sorted(nginx_listen)} published={sorted(published)}")

    # Dockerfile COPY targets exist
    df_pairs = [
        (ROOT / "backend/Dockerfile", ROOT, ["requirements.lock.txt", "backend/", "data/"]),
        (ROOT / "frontend/Dockerfile", ROOT / "frontend", ["package.json", "package-lock.json", "nginx.conf"]),
    ]
    for df, ctx, targets in df_pairs:
        text = df.read_text(encoding="utf-8")
        for t in targets:
            ok = t.rstrip("/") in text and (ctx / t).exists()
            check(ok, f"{df.parent.name}/Dockerfile COPY target exists: {t}")

    check((ROOT / "frontend/package-lock.json").exists(),
          "frontend package-lock.json committed (npm ci needs it)")

    # top-level compose keys
    check("volumes" in compose and {"graphdb-data", "weaviate-data"} <= set(compose["volumes"]),
          "named volumes declared")

    failed = 0
    for ok, name, detail in results:
        print(f"{'[PASS]' if ok else '[FAIL]'} {name}" + (f"  ({detail})" if detail and not ok else ""))
        failed += 0 if ok else 1
    print(f"\n{len(results)} checks, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
