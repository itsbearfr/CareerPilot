import json

import pytest
from app.adapters.base import SourceError
from app.adapters.pilot import Pilot


def fake(url, timeout, record, save, types):
    if url.endswith("robots.txt"):
        return 200, b"User-agent: *\nAllow: /", {}
    if "greenhouse" in url:
        return 200, b'{"jobs": []}', {}
    if "lever" in url:
        return 200, b"[]", {"Content-Type": "application/json"}
    return 200, b"<html><h1>Internship</h1></html>", {}


def pilot(tmp_path):
    return Pilot(tmp_path / "journal.json", sleep=lambda _: None)


def test_exact_manifest_and_single_use(tmp_path):
    p = pilot(tmp_path)
    assert len(p.config["sources"]) == 12
    assert sum(s["maximum_gets"] for s in p.config["sources"]) == 19
    with pytest.raises(FileExistsError):
        pilot(tmp_path)


def test_unapproved_url_rejected_before_transport(tmp_path):
    p = pilot(tmp_path)
    with pytest.raises(SourceError, match="url_not_approved"):
        p.get(p.config["sources"][0], "https://example.com", fake)
    assert not p.data["requests"]


def test_no_replay(tmp_path):
    p = pilot(tmp_path)
    s = p.config["sources"][0]
    p.get(s, s["urls"][0], fake)
    with pytest.raises(SourceError, match="replay_refused"):
        p.get(s, s["urls"][0], fake)


def test_policy_denies_document(tmp_path):
    p = pilot(tmp_path)
    s = p.config["sources"][6]
    p.get(s, s["urls"][0], fake)
    with pytest.raises(SourceError, match="policy_not_permitted"):
        p.get(s, s["urls"][1], fake, policy=(False, 10))


def test_conditional_pagination(tmp_path):
    p = pilot(tmp_path)
    s = p.config["sources"][5]
    p.get(s, s["urls"][0], fake)
    with pytest.raises(SourceError, match="pagination_condition"):
        p.get(s, s["urls"][1], fake, first_count=24)


def test_full_mock_batch_and_independence(tmp_path):
    p = pilot(tmp_path)

    def fail_one(url, *args):
        if "mongodb" in url:
            raise TimeoutError()
        return fake(url, *args)

    result = p.run(fail_one)
    assert len(result["requests"]) == 18
    assert result["sources"][0]["status"] == "stopped_no_retry"
    assert result["sources"][-1]["status"] == "document_observed"
    assert result["sources"][1]["coverage"] == "metadata_only"
    assert not result["production_enabled"]


def test_intent_survives_timeout(tmp_path):
    p = pilot(tmp_path)

    def timeout(*a):
        raise TimeoutError()

    with pytest.raises(TimeoutError):
        p.get(p.config["sources"][0], p.config["sources"][0]["urls"][0], timeout)
    assert len(json.loads(p.path.read_text())["requests"]) == 1


def test_batch_timeout(tmp_path):
    p = pilot(tmp_path)
    p.started -= 601
    with pytest.raises(SourceError, match="batch_deadline"):
        p.get(p.config["sources"][0], p.config["sources"][0]["urls"][0], fake)


def test_size_limit(tmp_path):
    p = pilot(tmp_path)
    with pytest.raises(SourceError, match="response_size"):
        p.get(
            p.config["sources"][0],
            p.config["sources"][0]["urls"][0],
            lambda *a: (200, b"x" * (2 * 1024 * 1024 + 1), {}),
        )
