"""Entity search: local BM25 index over the real graph + Weaviate client (mocked)."""
from entity_search import BM25LocalIndex, WeaviateEntitySearch


def test_bm25_finds_amd_entities(bm25):
    hits = bm25.search("risk factors for amd", limit=5)
    assert hits, "expected hits for a risk-factor AMD question"
    names = [h.name.lower() for h in hits]
    assert any("macular degeneration" in n or "amd" in n for n in names)


def test_bm25_limit_respected(bm25):
    assert len(bm25.search("vision", limit=3)) <= 3


def test_bm25_no_hits_for_gibberish(bm25):
    assert bm25.search("zzzqqqxxx") == []


def test_bm25_type_is_from_the_graph(bm25):
    hits = bm25.search("smoking", limit=5)
    assert any(h.type in ("risk_factor", "disease", "treatment", "symptom",
                          "gene", "test", "biomarker", "body_part", "complication",
                          "prognosis", "comorbidity", "progression") for h in hits)


def test_weaviate_client_builds_bM25_query_and_parses(monkeypatch):
    """The production client must issue the baseline's BM25 GraphQL query and
    parse Entity objects — verified with a mocked transport."""
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": {"Get": {"Entity": [
                {"name": "age-related macular degeneration", "type": "DISEASE"},
                {"name": "smoking", "type": "RISK_FACTOR"},
            ]}}}

    import entity_search as es

    def fake_post(url, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        return FakeResponse()

    monkeypatch.setattr(es.requests, "post", fake_post)
    client = WeaviateEntitySearch("http://weaviate:8080")
    hits = client.search("smoking amd", limit=5)

    assert captured["url"] == "http://weaviate:8080/v1/graphql"
    assert 'bm25: { query: "smoking amd" }, limit: 5' in captured["json"]["query"]
    assert 'Entity(bm25' in captured["json"]["query"]
    assert [(h.name, h.type) for h in hits] == [
        ("age-related macular degeneration", "DISEASE"),
        ("smoking", "RISK_FACTOR"),
    ]
