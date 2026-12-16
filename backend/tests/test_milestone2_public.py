import json

import pytest
from app.adapters.base import SourceError
from app.adapters.milestone2 import Batch, Structure


def fake(url, timeout, record, save, types):
    assert 0 < timeout <= 30
    body = b"User-agent: *\nAllow: /\n" if url.endswith("robots.txt") else b"<p>Role</p>"
    return 200, body, {}


def test_exact_journal_no_replay(tmp_path):
    b = Batch(tmp_path / "j.json", sleep=lambda _: None)
    first = b.config["requests"][0]
    b.get(first, fake)
    with pytest.raises(SourceError, match="replay"):
        b.get(first, fake)
    with pytest.raises(FileExistsError):
        Batch(tmp_path / "j.json")
    with pytest.raises(SourceError, match="allowlisted"):
        b.get({"url": "https://evil.invalid"}, fake)


def test_policy_denial_and_independent_groups(tmp_path):
    b = Batch(tmp_path / "j.json", sleep=lambda _: None)

    def deny(url, *args):
        return 200, b"User-agent: *\nDisallow: /\n", {}

    b.get(b.config["requests"][0], deny)
    with pytest.raises(SourceError, match="denied"):
        b.get(b.config["requests"][1], fake)
    b.get(b.config["requests"][3], fake)
    assert len(b.data["requests"]) == 2


def test_api_contract_dependency(tmp_path):
    b = Batch(tmp_path / "j.json", sleep=lambda _: None)
    item = b.config["requests"][-1]
    with pytest.raises(SourceError, match="dependency"):
        b.get(item, fake)
    b.responses = {"G1": (200, b"unverified docs"), "G2": (404, b"")}
    with pytest.raises(SourceError, match="contract"):
        b.get(item, fake)
    assert not b.data["requests"]


def test_redirect_and_timeout_consume_intent(tmp_path):
    b = Batch(tmp_path / "j.json")
    with pytest.raises(SourceError):
        b.get(b.config["requests"][0], lambda *a: (302, b"", {}))
    assert len(json.loads(b.path.read_text())["requests"]) == 1
    assert not b.responses


def test_structure_no_values_or_scripts():
    p = Structure()
    p.feed(
        '<script>secret</script><form><input name="email" value="private" required>'
        '<input type="file" accept=".pdf"><button>Submit</button></form>'
    )
    assert "secret" not in p.text
    assert p.fields[0]["native_required"]
    assert "value" not in p.fields[0]
    assert p.fields[1]["accept"] == ".pdf"
