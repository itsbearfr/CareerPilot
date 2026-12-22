"""Doubles exercise mechanics only. These are not MiniLM relevance measurements."""

from collections import OrderedDict
from threading import RLock
from types import SimpleNamespace

import pytest
from app.intelligence import semantic
from app.workbench import ranking
from app.workbench.retrieval import BATCH, reciprocal
from app.workbench.samples import catalogue, listing
from test_r5_matching import NOW, spec


class Double:
    revision = "test"

    def __init__(self):
        self.calls = []

    def encode(self, texts, *, scope):
        self.calls.append((scope, texts))
        import numpy as np

        return np.array([[1.0, float("Python" in t)] for t in texts])


@pytest.fixture
def fake(monkeypatch):
    pytest.importorskip("numpy")
    d = Double()
    monkeypatch.setattr(ranking, "model", lambda: d)
    monkeypatch.setattr(ranking, "available", lambda: ["minilm", "hybrid", "rrf"])
    return d


@pytest.mark.parametrize("method", ["minilm", "rrf", "hybrid"])
def test_eligible_input_and_final_boundary(method, fake):
    good = [listing(i) for i in range(131)]
    bad = [
        listing("bad", countries=["US"], description="TRAP"),
        listing("block", work_authorization=False, description="TRAP"),
        listing("hold", countries=[], description="TRAP"),
        listing("old", eligibility="ineligible", description="TRAP"),
    ]
    info = {}
    groups = ranking.rank(bad + good, spec(retrieval=method, limit=2), [], NOW, details=info)
    assert info["method"] == method and info["totals"] == dict(matches=131, review=1, excluded=3)
    assert len(groups["matches"]) == 2
    assert max(len(batch) for _, batch in fake.calls) <= BATCH
    assert all("TRAP" not in text for _, batch in fake.calls for text in batch)
    assert all(item["weights"]["retrieval"] == 0 for item in groups["excluded"])


@pytest.mark.parametrize("method", ["minilm", "rrf", "hybrid"])
def test_offline_fallback(method, monkeypatch):
    monkeypatch.delenv("CAREERPILOT_LOCAL_MINILM", raising=False)
    report = {}
    result = ranking.rank(catalogue(), spec(retrieval=method), [], NOW, details=report)
    reference = ranking.rank(catalogue(), spec(), [], NOW)
    assert report["method"] == "keyword" and report["fallback"] == "local_model_disabled"
    for k in result:
        assert [(v["key"], v["priority"]) for v in result[k]] == [
            (v["key"], v["priority"]) for v in reference[k]
        ]


@pytest.mark.parametrize("bad", ["throws", "short", "nan"])
def test_broken_inference(fake, bad):
    import numpy as np

    def broken(texts, *, scope):
        if bad == "throws":
            raise RuntimeError("do not echo")
        return np.array([] if bad == "short" else [[float("nan")]] * len(texts))

    fake.encode = broken
    report = {}
    ranking.rank(catalogue(), spec(retrieval="rrf"), [], NOW, details=report)
    assert report["method"] == "keyword" and report["fallback"] == "local_inference_failed"


def test_cross_encoder(fake):
    jobs = [listing(i) for i in range(30)] + [listing("bad", countries=["US"], description="TRAP")]
    info = {}
    q = spec(retrieval="minilm", rerank_k=4, limit=2)
    before = ranking.rank(jobs, q, [], NOW, details=info)["matches"]
    assert info["rerankFallback"]
    calls = []

    def predict(query, texts):
        calls.extend(texts)
        return [0, 3, 1, 2]

    info = {}
    after = ranking.rank(jobs, q, [], NOW, encoder=SimpleNamespace(predict=predict), details=info)[
        "matches"
    ]
    assert info["reranked"] == 4 and len(calls) == 4 and "TRAP" not in " ".join(calls)
    assert before[1]["key"] == after[0]["key"]
    assert before[1]["priority"] == after[0]["priority"]
    ranking.rank(jobs, q, [], NOW, encoder=SimpleNamespace(predict=lambda *_: []), details=info)
    assert info["rerankFallback"] == "local_rerank_failed"
    with pytest.raises(ValueError):
        spec(rerank_k=21)


def test_fusion_ties():
    a, b = reciprocal([42, 42], [0, 0], ["b", "a"])
    assert b == 1 and a < b


def test_real_cache_with_simulated_inference(monkeypatch):
    from app.dashboard import ownership
    from app.workbench import retrieval

    np = pytest.importorskip("numpy")
    model = semantic.LocalEmbeddings.__new__(semantic.LocalEmbeddings)
    model.cache = OrderedDict()
    model.hits = model.misses = 0
    model.np = np
    model.lock = RLock()
    model.revision = "demo"
    token = SimpleNamespace(ids=[1], attention_mask=[1], type_ids=[0])
    model.tokenizer = SimpleNamespace(encode_batch=lambda x: [token] * len(x))
    model.session = SimpleNamespace(
        get_inputs=lambda: [SimpleNamespace(name="attention_mask")],
        run=lambda _, feed: [np.ones((len(feed["attention_mask"]), 1, 2))],
    )
    monkeypatch.setattr(ranking, "model", lambda: model)
    monkeypatch.setattr(ranking, "available", lambda: ["minilm"])
    monkeypatch.setattr(semantic, "CACHE_SIZE", 20)
    user = ["one"]
    monkeypatch.setattr(ownership, "revalidate", lambda *_: user[0])

    def run(q="Python", text="job", version=1):
        info = {}
        retrieval.retrieve([("id", text)], q, "minilm", version, info)
        assert "fallback" not in info
        return model.misses

    assert run() == run() == 2 and model.hits == 2
    assert run(version=2) == 3 and run(q="SQL") == 4 and run(text="changed") == 5
    user[0] = "two"
    assert run() == 7
    model.revision = "later"
    assert run() == 9
    monkeypatch.setattr(retrieval, "POLICY", "next")
    assert run() == 11
    for i in range(24):
        run(text=str(i))
    assert len(model.cache) == 20


def test_missing_assets(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_LOCAL_MINILM", "1")
    monkeypatch.setattr(ranking, "available", lambda: ["keyword", "bm25"])
    info = {}
    ranking.rank(catalogue(), spec(retrieval="minilm"), [], NOW, details=info)
    assert info["method"] == "keyword" and info["fallback"] == "assets_missing"
