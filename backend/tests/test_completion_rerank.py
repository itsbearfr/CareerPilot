"""Synthetic logits and real pair tokenization. No candidate model or network."""

# ruff: noqa: F401,F811
import json
from hashlib import sha256
from types import SimpleNamespace

import pytest
from app.intelligence import cross_encoder as cross
from app.workbench.samples import listing
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import post


@pytest.fixture
def recorded(tmp_path, monkeypatch):
    tokenizers = pytest.importorskip("tokenizers")
    ort = pytest.importorskip("onnxruntime")
    np = pytest.importorskip("numpy")
    cache = tmp_path.resolve()
    monkeypatch.setattr(cross, "ASSETS", cache)
    tok = tokenizers.Tokenizer(
        tokenizers.models.WordLevel(
            {"[PAD]": 0, "[UNK]": 1, "SQL": 2, "TRAP": 3}, unk_token="[UNK]"
        )
    )
    tok.pre_tokenizer = tokenizers.pre_tokenizers.Whitespace()
    tok.post_processor = tokenizers.processors.TemplateProcessing(single="$A", pair="$A $B:1")
    raw = tok.to_str().encode()
    graph = b"synthetic, never serve"
    spec = json.dumps(
        dict(
            model=cross.MODEL,
            revision="f" * 40,
            graph=sha256(graph).hexdigest(),
            tokenizer=sha256(raw).hexdigest(),
        )
    ).encode()
    for name, value in [("manifest.json", spec), ("tokenizer.json", raw), ("model.onnx", graph)]:
        (cache / name).write_bytes(value)
    monkeypatch.setenv(cross.FLAG, sha256(spec).hexdigest())
    calls = []

    class Recorded:
        def __init__(self, model, sess_options, providers):
            assert providers == ["CPUExecutionProvider"] and model == graph
            assert sess_options.intra_op_num_threads <= 2

        def get_inputs(self):
            return [
                SimpleNamespace(name=name)
                for name in ["input_ids", "attention_mask", "token_type_ids"]
            ]

        def run(self, _outputs, feeds, run_options):
            ids = feeds["input_ids"]
            assert 3 not in ids and 1 in feeds["token_type_ids"]
            assert ids.shape[1] <= 256 and len(ids) <= 4
            calls.append(len(ids))
            return [np.arange(len(ids), dtype=np.float32).reshape(-1, 1)]

    monkeypatch.setattr(ort, "InferenceSession", Recorded)
    cross.load.cache_clear()
    yield cache, calls
    cross.load.cache_clear()


@pytest.mark.parametrize("path", ["manifest.json", "model.onnx", "tokenizer.json"])
def test_tampering_stops_before_loading(recorded, path):
    folder, calls = recorded
    (folder / path).write_bytes(b"wrong")
    assert cross.approved() is None
    assert not calls


@pytest.mark.integration
def test_explicit_search_and_disable(connected, recorded, monkeypatch):
    _, calls = recorded
    c = connected
    c.app.state.catalog = [listing(i) for i in range(6)] + [
        listing("bad", description="TRAP", work_authorization=False)
    ]

    def search(k):
        return post(c, "ranking", spec=dict(preferred=["SQL"], rerank_k=k, limit=2), details=True)

    base = search(0)
    assert not calls
    assert c.get(ROOT + "/ranking").json()["reranker"] is True
    ranked = search(4)
    assert calls == [4] and ranked["info"]["reranked"] == 4
    assert ranked["info"]["totals"] == base["info"]["totals"]
    assert ranked["groups"]["matches"][0]["assessment"]["rerankScore"] == 3
    assert ranked["groups"]["excluded"] == base["groups"]["excluded"]
    monkeypatch.delenv(cross.FLAG)
    off = search(4)
    assert off["groups"] == base["groups"]
    assert off["info"]["rerankFallback"] == "no_approved_encoder_or_empty_input"


def test_bounds(recorded):
    _, calls = recorded
    model = cross.approved()
    for query, docs in [("x", ["d"] * 21), ("x" * 2001, ["d"]), ("x", ["d" * 20001]), ("", ["d"])]:
        with pytest.raises(ValueError):
            model.predict(query, docs)
    assert not calls
    assert len(model.predict("SQL", ["SQL " * 1000] * 20)) == 20
    assert calls == [4] * 5
