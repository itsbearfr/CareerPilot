"""R7 approval continuity in its own disposable rehearsal fixture. No dispatch."""

from contextlib import ExitStack
from hashlib import sha256
from uuid import uuid4

from benchmark_ingestion import initialize
from board_smoke import API, read
from evaluate_outreach import boot, create, decision, evidence
from outreach_smoke import candidate, isolated, jobs, pdf, post
from studio_smoke import upload

DRAFT = API + "/studio/draft"
EXPORT = API + "/studio/export"


def approve_draft(c, preset):
    args = dict(pasted="Required: Python, SQL", preset=preset)
    page = c.post(DRAFT, json=args).json()
    choices = page["choices"]
    if preset == "ai":
        choices.reverse()
    saved = c.post(
        DRAFT, json=dict(**args, choices=choices, action="save", binding=page["binding"])
    )
    saved.raise_for_status()
    uid = saved.json()["id"]
    result = c.post(EXPORT, json=dict(version=uid, binding=page["binding"]))
    result.raise_for_status()
    manifest = result.json()
    for _ in range(2):
        res = c.get(EXPORT + "/" + uid + "/pdf")
        assert sha256(res.content).hexdigest() == manifest["files"]["pdf"]["sha256"]
    return manifest


def check(private):
    from app.opportunities.identity import legacy_key
    from app.workbench.samples import listing

    network = []
    rows = jobs()
    separate = listing("separate", route="email", accepts_enquiries=True)
    rows.append(separate)
    with isolated(private, network, 45489, "handoff") as target, ExitStack() as stack:
        c, app, _, _ = boot(stack, target, rows, network)
        docs = candidate(c, app)
        key = docs[1]["document_id"]
        assert docs[1]["version"] == 2
        bound = decision(c, create(c, app, rows[0], key), "approve")
        second = decision(c, create(c, app, separate, key), "approve")

        def snapshot():
            asset = app.state.assistant.download(key, "original").read_bytes()
            assert sha256(asset).hexdigest() == key
            record = next(r for r in read(c, "/outreach")["items"] if r["key"] == bound["key"])
            return (
                asset,
                record["revision"],
                record["packageHash"],
                record["attachment"],
                record["binding"],
                evidence(app),
            )

        before = snapshot()
        assert (
            before[3]["version"] == 2
            and before[3]["sha256"] == key
            and not any(before[-1].values())
        )
        versions = []
        for preset in ("ai", "backend"):
            versions.append(approve_draft(c, preset))
            assert snapshot() == before
        new = versions[-1]["files"]["pdf"]["sha256"]
        assert key != new and new != versions[0]["files"]["pdf"]["sha256"]
        args = dict(key=second["key"], revision=second["revision"], document=new)
        fresh = post(c, **args)
        assert "attachment" in fresh["changedFields"]
        updated = post(c, **args, action="save", binding=fresh["binding"], operation=str(uuid4()))
        assert updated["attachment"]["sha256"] == new
        assert updated["revision"] == second["revision"] + 1 and "approvedUntil" not in updated
        assert updated["history"][-1]["packageHash"] == second["packageHash"]
        assert updated["history"][-1]["attachment"]["sha256"] == key
        assert any(
            a["package"] == second["packageHash"] and a["sha256"] == key
            for a in c.get(EXPORT).json()["attachments"]
        )
        assert snapshot() == before
        for bad in (versions[0]["files"]["docx"]["sha256"], "a" * 64):
            assert (
                c.post(
                    API + "/outreach",
                    json=dict(
                        key=legacy_key(rows[1]),
                        version=read(c, "/outreach")["version"],
                        document=bad,
                    ),
                ).status_code
                == 409
            )
        path = app.state.assistant.download(key, "original")
        try:
            path.write_bytes(pdf("Damaged local copy"))
            assert (
                c.post(
                    API + "/outreach",
                    json=dict(
                        key=bound["key"],
                        revision=bound["revision"],
                        version=read(c, "/outreach")["version"],
                        document=key,
                    ),
                ).status_code
                == 409
            )
        finally:
            path.write_bytes(before[0])
        assert snapshot() == before
        assert (
            c.post(DRAFT, json=dict(action="restore", previous=versions[0]["version"])).status_code
            == 200
        )
        replacement = upload(c, pdf("New local student base"), "pdf")
        v = read(c, "/studio/library")["profile"]["version"]
        c.post(
            API + "/studio/library/review",
            json=dict(expected_version=v, source=replacement["source"], approveBase=True),
        ).raise_for_status()
        assert snapshot() == before
        assert post(c, key=updated["key"], revision=updated["revision"], document=new)["holds"]
        print("CV v2", key, len(before[0]), "bytes, revision", before[1], "package", before[2])
        print(
            "Unchanged",
            snapshot() == before,
            "replacement revision",
            updated["revision"],
            "fresh approval required",
            before[-1],
        )
    assert not network


if __name__ == "__main__":
    check(initialize())
