import json

import pytest
from app.browser.compatibility import analyze_field, analyze_schema, map_verified
from app.browser.inspection import ROOT
from app.browser.local import LocalBrowser


def field(**kwargs):
    return {
        "key": "contact",
        "type": "text",
        "label": "Contact",
        "required": True,
        "disabled": False,
        "multiple": False,
        **kwargs,
    }


@pytest.mark.parametrize(
    "kind,value",
    [
        ("email", "student@example.invalid"),
        ("tel", "+91 99999 00000"),
        ("url", "https://portfolio.invalid/project"),
        ("date", "2027-05-20"),
    ],
)
def test_typed_explicit_verified_mapping(kind, value):
    report = map_verified(
        {"fields": [field(type=kind)]}, {"contact": "verified_contact"}, {"verified_contact": value}
    )
    assert report["fields"][0]["mapped_value"] == value
    assert not report["execution_authorized"] and not report["manual_intervention"]


@pytest.mark.parametrize(
    "kind,value",
    [
        ("email", "not-an-email"),
        ("tel", "next month"),
        ("url", "javascript:evil()"),
        ("url", "https://user@host.invalid"),
        ("date", "May 2027"),
        ("date", "2027-02-30"),
    ],
)
def test_bad_values_remain_manual(kind, value):
    result = map_verified({"fields": [field(type=kind)]}, {"contact": "fact"}, {"fact": value})
    assert result["manual_intervention"] and result["fields"][0]["mapped_value"] is None


@pytest.mark.parametrize(
    "native,aria,label,conflict",
    [
        (False, "true", "Name", True),
        (False, None, "Name *", True),
        (True, "false", "Name", True),
        (True, "true", "Name *", False),
        (False, None, "Optional", False),
    ],
)
def test_required_evidence_never_infers_server_validation(native, aria, label, conflict):
    result = analyze_field(field(required=native, aria_required=aria, label=label))
    assert result["required_conflict"] == conflict
    assert result["server_requirement"] == "unverified"
    assert bool(result["manual_reasons"]) == conflict


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"role": "combobox"}, "custom_combobox_unverified"),
        ({"label": ""}, "unlabeled_or_auxiliary_control"),
        ({"hidden": True}, "hidden_disabled_or_auxiliary"),
        ({"name": "website"}, "potential_honeypot"),
        ({"label": "Work authorization"}, "personal_confirmation_required"),
        ({"label": "I consent"}, "personal_confirmation_required"),
        ({"type": "checkbox"}, "personal_confirmation_required"),
        ({"type": "password"}, "unsupported_field_type"),
    ],
)
def test_manual_controls_cannot_map(overrides, reason):
    result = map_verified({"fields": [field(**overrides)]}, {"contact": "fact"}, {"fact": "yes"})
    assert reason in result["fields"][0]["manual_reasons"]
    assert result["fields"][0]["mapped_value"] is None


def test_file_requirements_are_hints_and_not_upload_authority():
    r = analyze_field(field(type="file", accept=".pdf,.docx", size_hint="PDF up to 10 MB"))
    assert r["file_formats"] == [".docx", ".pdf"]
    assert r["file_size_hint_bytes"] == 10_000_000
    assert not r["file_size_is_server_verified"] and not r["auto_mapping_allowed"]
    ambiguous = analyze_field(field(type="file", accept="", size_hint="10 MB or 20 MB"))
    assert ambiguous["file_size_hint_bytes"] is None
    assert "file_format_unconfirmed" in ambiguous["manual_reasons"]


def test_ambiguous_identity_and_missing_mapping():
    r = analyze_schema({"fields": [field(), field()]})
    assert all("ambiguous_field_identity" in f["manual_reasons"] for f in r["fields"])
    r = map_verified({"fields": [field()]}, {"contact": ["a", "b"]}, {"a": "value"})
    assert r["manual_intervention"] and r["fields"][0]["mapped_value"] is None


def test_malformed_url_fact_is_manual_instead_of_exception():
    result = map_verified(
        {"fields": [field(type="url")]}, {"contact": "fact"}, {"fact": "https://[invalid"}
    )
    assert result["manual_intervention"]
    assert result["fields"][0]["mapped_value"] is None


@pytest.mark.browser
def test_local_browser_extraction_connected_to_compatibility_analysis():
    with LocalBrowser("greenhouse") as browser:
        browser.page.locator("form").evaluate("""f=>{f.innerHTML=`
          <label>Email *<input id="email" type="email" aria-required="true"></label>
          <label>Start date<input id="date" type="date" required></label>
          <label>Country<input id="country" role="combobox"></label>
          <div data-file-control><label>Resume<input id="resume" type="file"
            accept=".pdf,.docx"></label><span>Maximum 10 MB</span></div>`}""")
        report = browser.compatibility()
        assert report["fields"][0]["required_conflict"]
        assert report["fields"][1]["type"] == "date"
        assert "custom_combobox_unverified" in report["fields"][2]["manual_reasons"]
        assert report["fields"][3]["file_size_hint_bytes"] == 10_000_000
        assert not report["execution_authorized"]


@pytest.mark.browser
@pytest.mark.parametrize(
    "case",
    json.loads((ROOT / "backend/fixtures/phase5d_static_structures.json").read_text("utf-8"))[
        "cases"
    ],
    ids=lambda case: case["id"],
)
def test_phase5d_synthetic_reconstructions_enter_manual_review(case):
    with LocalBrowser("greenhouse") as browser:
        browser.page.locator("body").evaluate("(e, html)=>{e.innerHTML=html}", case["html"])
        result = browser.compatibility()
        assert result["manual_intervention"] and not result["execution_authorized"]
        assert [r["required_evidence"]["native"] for r in result["fields"]] == case[
            "native_required"
        ]
