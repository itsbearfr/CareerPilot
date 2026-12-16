from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from app.applications.domain import ApplicationError
from app.campaigns.contact_http import CanonicalRedirect
from app.campaigns.contact_verification import (
    Reads,
    canonical_target,
    effective,
    evidence,
    follow_link,
    official,
    select_due,
)

NOW = datetime(2026, 12, 9, tzinfo=UTC)
CONFIG = {"profile": {"candidate": {"skills": {"status": "verified", "value": ["Python", "SQL"]}}}}
HTML = (
    b"<h1>Software careers</h1><p>Join our team building Python products in Jaipur.</p>"
    b'<a href="mailto:jobs@company.invalid">jobs@company.invalid</a>'
)


def contact():
    return SimpleNamespace(
        id="c",
        email="jobs@company.invalid",
        company_key="key",
        opted_out=False,
        verified=False,
        details={"prospect": {"company": "Synthetic Company"}},
    )


def test_exact_professional_evidence_preserves_optout_and_original():
    c = contact()
    e = evidence(c, "https://company.invalid/careers", HTML, CONFIG, NOW)
    assert e["prospect"]["location"] == "Jaipur, Rajasthan"
    assert e["prospect"]["startup"] is None
    assert e["prospect"]["relevant_candidate_skills"] == ["Python"]
    c.opted_out = True
    enriched = effective([c], {c.id: e})[0]
    assert enriched.verified and enriched.opted_out
    assert not c.verified and "professional_verification" not in c.details


@pytest.mark.parametrize(
    "raw",
    [
        HTML.replace(b"mailto:jobs", b"mailto:billing"),
        HTML.replace(b">jobs@", b">other@"),
        b"<script>" + HTML + b"</script>",
        HTML.replace(b"Python", b"NoSQL"),
        HTML + b" Application fee required",
        HTML + b" Scraping prohibited",
    ],
)
def test_missing_or_unsafe_evidence_is_held(raw):
    with pytest.raises(ApplicationError):
        evidence(contact(), "https://company.invalid/careers", raw, CONFIG, NOW)


@pytest.mark.parametrize(
    "url",
    [
        "https://company.invalid.evil.test/",
        "http://company.invalid",
        "https://u:p@company.invalid/",
        "https://127.0.0.1/",
        "https://company.invalid/?token=x",
        "https://company.invalid:444/",
    ],
)
def test_nonofficial_destination_not_enrolled(url):
    assert not official(url, "company.invalid")


def test_reads_record_intent_before_network_and_never_retry(tmp_path):
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        assert '"status": "intent"' in next(tmp_path.glob("*.json")).read_text()
        raise ValueError("http_403")

    reads = Reads(tmp_path, fetch=fetch, sleep=lambda _: None)
    with pytest.raises(ValueError):
        reads.get("https://company.invalid/robots.txt")
    assert len(calls) == 1
    assert reads.journal[0]["reason"] == "http_403"


def test_policy_canonicalization_and_document_slash_are_bounded(tmp_path):
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        if url == "https://company.invalid/robots.txt":
            raise CanonicalRedirect("https://www.company.invalid/robots.txt")
        if url.endswith("robots.txt"):
            return b"User-agent: *\nDisallow: /private\nCrawl-delay: 12", "text/plain"
        if url.endswith("/careers"):
            raise CanonicalRedirect("/careers/")
        return HTML, "text/html"

    delays = []
    reads = Reads(tmp_path, fetch=fetch, sleep=delays.append)
    policy, url = reads.policy("https://company.invalid/careers", "company.invalid")
    body, final = reads.document(url, policy, "company.invalid")
    assert body == HTML and final == "https://www.company.invalid/careers/"
    assert len(calls) == 4 and len(reads.journal) == 4
    assert max(delays) > 11
    assert sum(x["status"] == "redirect" for x in reads.journal) == 2


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.invalid/robots.txt",
        "http://company.invalid/robots.txt",
        "https://company.invalid:invalid/robots.txt",
        "https://company.invalid/login",
        "https://company.invalid/robots.txt?key=secret",
        "https://127.0.0.1/robots.txt",
    ],
)
def test_unsafe_policy_redirect_rejected(target):
    with pytest.raises(ApplicationError):
        canonical_target(
            "https://company.invalid/robots.txt", target, "company.invalid", policy=True
        )


def test_redirect_destination_requires_robots_permission(tmp_path):
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        raise CanonicalRedirect("/private")

    reads = Reads(tmp_path, fetch=fetch, sleep=lambda _: None)
    with pytest.raises(ApplicationError, match="robots_denied"):
        reads.document(
            "https://company.invalid/careers",
            b"User-agent: *\nDisallow: /private",
            "company.invalid",
        )
    assert len(calls) == 1


def test_document_cross_host_redirect_rejects_unverified_policy_redirect(tmp_path):
    def fetch(url, timeout):
        if url == "https://company.invalid/robots.txt":
            return b"User-agent: *\nAllow: /", "text/plain"
        raise CanonicalRedirect(
            "https://company.invalid/robots.txt"
            if url.endswith("robots.txt")
            else "https://www.company.invalid/careers"
        )

    reads = Reads(
        tmp_path,
        fetch=fetch,
        sleep=lambda _: None,
    )
    with pytest.raises(ApplicationError, match="redirect_host_policy_unverified"):
        reads.document(
            "https://company.invalid/careers", b"User-agent: *\nAllow: /", "company.invalid"
        )
    assert len(reads.journal) == 3


@pytest.mark.parametrize("denied", [False, True])
def test_canonical_host_policy_precedes_document_and_follow_link(tmp_path, denied):
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        if url == "https://company.invalid/robots.txt":
            return b"User-agent: *\nAllow: /", "text/plain"
        if url == "https://company.invalid/":
            raise CanonicalRedirect("https://www.company.invalid/")
        if url.endswith("robots.txt"):
            return (
                b"User-agent: *\nDisallow: /"
                if denied
                else b"User-agent: *\nDisallow: /private\nCrawl-delay: 12"
            ), "text/plain"
        return HTML, "text/html"

    reads = Reads(tmp_path, fetch=fetch, sleep=lambda _: None)
    policy, url = reads.policy("https://company.invalid/", "company.invalid")
    if denied:
        with pytest.raises(ApplicationError, match="robots_denied"):
            reads.document(url, policy, "company.invalid")
        assert len(calls) == 3
    else:
        assert reads.document(url, policy, "company.invalid")[1] == "https://www.company.invalid/"
        # Caller still has the original policy: the fetched target-host policy must
        # govern subsequent links, not the permissive apex policy.
        with pytest.raises(ApplicationError, match="robots_denied"):
            reads.document("https://www.company.invalid/private", policy, "company.invalid")
        assert len(calls) == 4
    assert calls[2] == "https://www.company.invalid/robots.txt"


def test_new_contact_is_deferred_without_spending_or_increasing_budget(tmp_path):
    reads = Reads(tmp_path, fetch=lambda *_: (HTML, "text/html"), sleep=lambda _: None)
    for i in range(5):
        reads.get(f"https://host{i}.invalid/")
    assert not reads.can_start_contact()
    reads.get("https://last.invalid/")
    with pytest.raises(ApplicationError, match="contact_batch_get_limit"):
        reads.get("https://overflow.invalid/")
    assert len(reads.journal) == 6


def test_batch_deferral_preserves_unattempted_contact_record(tmp_path, monkeypatch):
    from copy import deepcopy

    from app.campaigns import contact_verification as module

    first, second = imported("a", "company.invalid"), imported("b", "next.invalid")
    old = {
        "status": "held",
        "reason": "dns_failed",
        "observed_at": (NOW - timedelta(days=2)).isoformat(),
    }
    row = SimpleNamespace(data={"contact_verification": {second.id: deepcopy(old)}}, version=1)

    class Sessions:
        def __init__(self, values):
            self.values = values

        def __call__(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def begin(self):
            return self

        def scalars(self, *args):
            return self.values

    monkeypatch.setattr(module, "state", lambda _: row)
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        if url.endswith("robots.txt"):
            return b"User-agent: *\nAllow: /", "text/plain"
        if url == "https://company.invalid":
            raise CanonicalRedirect("https://www.company.invalid/")
        if url == "https://company.invalid/":
            raise CanonicalRedirect("https://www.company.invalid/")
        if url.endswith("/careers"):
            return HTML, "text/html"
        return b'<a href="/careers">Jobs</a>', "text/html"

    reads = Reads(tmp_path, fetch=fetch, sleep=lambda _: None)
    host = SimpleNamespace(
        sessions=Sessions([first, second]), outreach_sessions=Sessions([]), config=CONFIG
    )
    result = module.verify_next(host, reads=reads, now=NOW)
    assert result["checked"] == result["verified"] == result["deferred"] == 1
    assert result["requests"] == 5
    assert row.data["contact_verification"][second.id] == old
    assert not any("next.invalid" in url for url in calls)


def test_redirect_loop_stops_after_one_hop(tmp_path):
    reads = Reads(
        tmp_path,
        fetch=lambda *_: (_ for _ in ()).throw(CanonicalRedirect("/careers/")),
        sleep=lambda _: None,
    )
    with pytest.raises(ApplicationError, match="canonical_redirect_limit"):
        reads.document(
            "https://company.invalid/careers", b"User-agent: *\nAllow: /", "company.invalid"
        )
    assert len(reads.journal) == 2


def test_careers_link_precedes_contact_footer_without_guessing():
    raw = b'<a href="/contact">Contact</a><a href="/careers">Jobs</a>'
    assert follow_link(raw, "https://company.invalid/", "company.invalid") == (
        "https://company.invalid/careers"
    )
    assert (
        follow_link(
            b'<a href="https://evil.invalid/careers">Jobs</a>',
            "https://company.invalid/",
            "company.invalid",
        )
        is None
    )


def imported(cid, domain, *, location=None):
    c = contact()
    c.id, c.email = cid, "jobs@" + domain
    c.details = {
        "prospect": {"company": "Synthetic", "location": location},
        "source_imports": {"fixture": {"row": {"website": "https://" + domain}}},
    }
    return c


def test_legacy_redirect_recovery_is_not_starved_by_unseen_imports():
    fresh = imported("fresh", "fresh.invalid")
    old = imported("old", "old.invalid")
    jaipur = imported("jaipur", "jaipur.invalid", location="Jaipur, Rajasthan")
    records = {
        old.id: {
            "status": "held",
            "reason": "http_301",
            "observed_at": (NOW - timedelta(days=2)).isoformat(),
        }
    }
    assert [c.id for c, _ in select_due([fresh, old, jaipur], records, NOW)] == ["jaipur", "old"]
    # It does not reset the hold or infer that its address is verified.
    assert records[old.id]["status"] == "held" and not old.verified
    records[old.id]["reason"] = "exact_visible_and_mailto_required"
    assert [c.id for c, _ in select_due([fresh, old], records, NOW)] == ["fresh", "old"]


@pytest.mark.parametrize("reason", ["http_301", "http_308"])
def test_recovery_preserves_cooldown_restrictions_and_company_bound(reason):
    contacts = [
        imported(str(i), domain)
        for i, domain in enumerate(
            ["recent.invalid", "denied.invalid", "same.invalid", "same.invalid", "next.invalid"]
        )
    ]
    stale = (NOW - timedelta(days=2)).isoformat()
    records = {c.id: {"status": "held", "reason": reason, "observed_at": stale} for c in contacts}
    records["0"]["observed_at"] = (NOW - timedelta(hours=23)).isoformat()
    records["1"]["restricted"] = True
    selected = select_due(contacts, records, NOW)
    assert [c.id for c, _ in selected] == ["2", "4"]
    contacts[4].opted_out = True
    assert [c.id for c, _ in select_due(contacts, records, NOW)] == ["2"]


def test_stale_bound_overlay_supplies_observed_source_without_mutating_import():
    c = contact()
    old = evidence(c, "https://company.invalid/careers", HTML, CONFIG, NOW - timedelta(days=2))
    assert select_due([c], {c.id: old}, NOW) == [(c, "https://company.invalid/careers")]
    assert "professional_verification" not in c.details
    old["contact_sha256"] = "0" * 64
    assert select_due([c], {c.id: old}, NOW) == []


def test_stale_verified_lead_refresh_not_starved_and_recorded_domain_skipped():
    known, new = imported("known", "known.invalid"), imported("new", "new.invalid")
    old = evidence(
        known,
        "https://known.invalid/careers",
        HTML.replace(b"company.invalid", b"known.invalid"),
        CONFIG,
        NOW - timedelta(days=2),
    )
    assert [c.id for c, _ in select_due([new, known], {known.id: old}, NOW)] == ["known", "new"]
    assert [
        c.id
        for c, _ in select_due(
            [new, known], {known.id: old}, NOW, excluded_domains={"known.invalid"}
        )
    ] == ["new"]
    assert old["observed_at"] == (NOW - timedelta(days=2)).isoformat()
    old["restricted"] = True
    assert [c.id for c, _ in select_due([new, known], {known.id: old}, NOW)] == ["new"]


@pytest.mark.parametrize("stamp", ["bad", "2026-12-08T00:00:00", "2026-12-10T00:00:00+00:00"])
def test_bad_or_future_timestamp_does_not_abort_or_clear_other_contacts(stamp):
    bad, good = imported("bad", "bad.invalid"), imported("good", "good.invalid")
    assert [c.id for c, _ in select_due([bad, good], {bad.id: {"observed_at": stamp}}, NOW)] == [
        "good"
    ]


def test_mailto_scheme_is_case_insensitive_but_exact_address_still_required():
    assert (
        evidence(
            contact(),
            "https://company.invalid/careers",
            HTML.replace(b"mailto:", b"MAILTO:"),
            CONFIG,
            NOW,
        )["status"]
        == "verified"
    )
    with pytest.raises(ApplicationError, match="exact_visible_and_mailto_required"):
        evidence(
            contact(),
            "https://company.invalid/careers",
            HTML.replace(b"mailto:jobs", b"MAILTO:billing"),
            CONFIG,
            NOW,
        )
