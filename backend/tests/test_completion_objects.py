"""A private, version-aware recording client. No endpoint or user data."""

from copy import deepcopy
from io import BytesIO

import pytest
from app.workbench import exports
from fastapi import HTTPException


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_STUDIO_PRIVATE_OBJECTS", "1")
    entry = exports.finalize(tmp_path, b"example", "pdf")
    state = dict(owner="one", calls=[], data={}, broken=False, lose=False)

    class Store:
        def put_object(self, **kwargs):
            assert kwargs["ACL"] == "private" and kwargs["IfNoneMatch"] == "*"
            assert kwargs["ServerSideEncryption"] == "AES256"
            assert kwargs["Bucket"] == "fake"
            key = kwargs["Key"]
            assert key not in state["data"]
            state["calls"].append("put")
            state["data"][key] = kwargs["Body"]
            return dict(VersionId="first")

        def get_object(self, **kwargs):
            state["calls"].append("get")
            assert kwargs["VersionId"] == "first"
            data = state["data"][kwargs["Key"]]
            if state["broken"]:
                state["owner"] = "other"
            return dict(Body=BytesIO(data), VersionId="first")

        def delete_object(self, **kwargs):
            state["calls"].append("delete")
            assert kwargs["VersionId"] == "first"
            del state["data"][kwargs["Key"]]
            if state["lose"]:
                raise TimeoutError
            return dict(VersionId="first")

    store = exports.PrivateObjects(Store(), "fake", "one", 4, lambda: state["owner"], lambda: 1)
    return store, entry, state, tmp_path


def test_only_matching_copy_can_be_removed(setup):
    store, entry, state, root = setup
    receipt = store.backup(root, entry, "pdf")
    assert state["calls"] == ["put", "get"]
    for key, value in (("version", "later"), ("bucket", "different"), ("key", "wrong")):
        with pytest.raises(HTTPException):
            store.remove_copy(root, entry, "pdf", {**receipt, key: value})
    assert state["calls"] == ["put", "get"]
    store.remove_copy(root, entry, "pdf", receipt)
    assert state["calls"] == ["put", "get", "get", "delete"]
    assert exports.read(root, entry, "pdf") == b"example"
    with pytest.raises(KeyError):
        store.get(entry, version="first")


@pytest.mark.parametrize("fault", ["revoked", "corrupt", "missing", "lost", "during"])
def test_hold_without_retry(setup, fault):
    store, entry, state, root = setup
    receipt = store.backup(root, entry, "pdf")
    if fault == "revoked":
        state["owner"] = "other"
    if fault == "corrupt":
        state["data"][receipt["key"]] = b"changed"
    if fault == "missing":
        root = root / "missing"
    state["broken"] = fault == "during"
    state["lose"] = fault == "lost"
    with pytest.raises(HTTPException) as error:
        store.remove_copy(root, entry, "pdf", receipt)
    assert state["calls"].count("delete") == int(fault == "lost")
    if fault == "lost":
        assert error.value.detail == "private_object_outcome_unknown"
        with pytest.raises(HTTPException):
            store.remove_copy(root, entry, "pdf", receipt)
        with pytest.raises(HTTPException):
            store.backup(root, entry, "pdf")
        assert state["calls"] == ["put", "get", "get", "delete"]


@pytest.mark.parametrize("size", [0, -2, True, 5000001])
def test_bound_before_io(setup, size):
    store, entry, state, root = setup
    invalid = deepcopy(entry)
    invalid["size"] = size
    with pytest.raises(HTTPException):
        store.get(invalid)
    assert not state["calls"]
