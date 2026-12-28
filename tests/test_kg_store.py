"""Store adapters: InMemoryKGStore queries on the real graph + GraphDBStore
SPARQL construction/parsing with a mocked HTTP transport."""


def test_inmemory_pairwise_requires_both_sides(kg_store):
    """Pairwise = relations whose subject AND object are both among the names."""
    pair = {"smoking", "age-related macular degeneration"}
    pairwise = kg_store.pairwise_relations(pair)
    assert pairwise, "smoking<->AMD relations exist in the shipped graph"
    assert all(
        r.subject_name in pair and r.object_name in pair
        for r in pairwise
    )
    # and at least one actually connects the two
    assert any(
        {r.subject_name, r.object_name} == pair for r in pairwise
    )


def test_inmemory_per_entity_relations_touch_the_entity(kg_store):
    rels = kg_store.relations_for_entities({"smoking"})
    assert rels, "smoking participates in relations"
    assert all(
        r.subject_name == "smoking" or r.object_name == "smoking" for r in rels
    )


def test_inmemory_relations_carry_provenance_and_source(kg_store):
    for r in kg_store.relations_for_entities({"smoking"})[:20]:
        assert r.pub_id, "shipped data is 100% provenance-covered"
        assert r.source == "llmkgraph"


def test_inmemory_dedupes_identical_triples(kg_store):
    rels = kg_store.relations_for_entities({"smoking"})
    keys = [(r.subject_name, r.predicate, r.object_name, r.pub_id) for r in rels]
    assert len(keys) == len(set(keys))


def test_graphdb_store_sparql_shape_and_parsing(monkeypatch):
    """GraphDBStore must build the ported SPARQL (FILTER over sanitized local
    names, OPTIONAL provenance + type lookups) and parse bindings."""
    import kg_store as ksm

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"results": {"bindings": [
                {"subject": {"value": f"{ksm.ONT_NS}smoking"},
                 "predicate": {"value": f"{ksm.ONT_NS}cause"},
                 "object": {"value": f"{ksm.ONT_NS}age_related_macular_degeneration"},
                 "publication": {"value": f"{ksm.ONT_NS}pub_12345"},
                 "subjectType": {"value": f"{ksm.ONT_NS}RISK_FACTOR"},
                 "objectType": {"value": f"{ksm.ONT_NS}DISEASE"}},
            ]}}

    def fake_post(url, data=None, headers=None, timeout=None):
        captured["url"] = url
        captured["data"] = data
        return FakeResponse()

    monkeypatch.setattr(ksm.requests, "post", fake_post)
    store = ksm.GraphDBStore("http://graphdb:7200/", "amd_hybrid")

    out = store.pairwise_relations({"smoking", "age-related macular degeneration"})
    query = captured["data"]["query"]
    assert captured["url"] == "http://graphdb:7200/repositories/amd_hybrid"
    assert "ont:smoking" in query and "ont:age_related_macular_degeneration" in query
    assert "&&" in query            # pairwise: both sides required
    assert "prov:wasDerivedFrom" in query

    assert len(out) == 1
    r = out[0]
    assert r.subject_name == "smoking" and r.object_name == "age related macular degeneration"
    assert r.predicate == "cause" and r.pub_id == "pub.12345"
    assert r.subject_type == "risk_factor" and r.object_type == "disease"
    assert r.source == "llmkgraph"

    # per-entity variant uses || (either side)
    store.relations_for_entities({"smoking"})
    assert "||" in captured["data"]["query"]


def test_graphdb_store_rejects_bad_repo_id():
    import pytest
    import kg_store as ksm
    with pytest.raises(ValueError):
        ksm.GraphDBStore("http://graphdb:7200", "bad repo id!")
