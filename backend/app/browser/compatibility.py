"""Conservative static field analysis and explicit verified-fact mapping. No browser actions."""

import re
from datetime import date
from urllib.parse import urlsplit

SUPPORTED = {"text", "textarea", "email", "tel", "url", "date", "select-one", "checkbox", "file"}
MANUAL_WORDS = re.compile(
    r"consent|certify|declar|privacy|sponsor|authorization|disabil|gender|race|"
    r"assessment|interview|citizen|criminal",
    re.I,
)


def analyze_field(field):
    label = " ".join((field.get("label") or "").split())
    native = field.get("required")
    aria = field.get("aria_required")
    visual = bool(re.search(r"\*|\brequired\b", label, re.I))
    positive = native is True or aria == "true" or visual
    conflicts = positive and (native is False or aria == "false")
    reasons = []
    kind = field.get("type")
    if kind not in SUPPORTED:
        reasons.append("unsupported_field_type")
    if conflicts:
        reasons.append("required_evidence_conflict")
    if field.get("role") in {"combobox", "listbox"} or field.get("custom_combobox"):
        reasons.append("custom_combobox_unverified")
    if not label:
        reasons.append("unlabeled_or_auxiliary_control")
    if kind == "hidden" or field.get("hidden") or field.get("disabled"):
        reasons.append("hidden_disabled_or_auxiliary")
    if re.fullmatch(r"website|fax|company_website|honeypot", field.get("name") or label, re.I):
        reasons.append("potential_honeypot")
    if MANUAL_WORDS.search(label) or kind == "checkbox":
        reasons.append("personal_confirmation_required")
    accept = field.get("accept") or ""
    formats = sorted({v.strip().lower() for v in accept.split(",") if v.strip()})
    size_text = field.get("size_hint") or ""
    sizes = re.findall(r"(\d+(?:\.\d+)?)\s*(MB|KB|bytes)\b", size_text, re.I)
    size = None
    if len(sizes) == 1:
        size = int(
            float(sizes[0][0]) * {"mb": 1_000_000, "kb": 1000, "bytes": 1}[sizes[0][1].lower()]
        )
    if kind == "file":
        reasons.append("controlled_asset_review_required")
        if not formats or any(v in {"*", "*/*"} for v in formats):
            reasons.append("file_format_unconfirmed")
        if size is None:
            reasons.append("file_size_unconfirmed")
        if field.get("multiple"):
            reasons.append("multiple_upload_manual_review")
    return {
        "key": field.get("key"),
        "type": kind,
        "label": label,
        "required_evidence": {"native": native, "aria": aria, "visual": visual},
        "required_observed": positive,
        "required_conflict": conflicts,
        "server_requirement": "unverified",
        "file_formats": formats,
        "file_size_hint_bytes": size,
        "file_size_is_server_verified": False,
        "manual_reasons": reasons,
        "auto_mapping_allowed": not reasons,
    }


def analyze_schema(schema):
    fields = schema.get("fields", [])
    keys = [f.get("key") for f in fields]
    reports = [analyze_field(f) for f in fields]
    for report in reports:
        if not report["key"] or keys.count(report["key"]) > 1:
            report["manual_reasons"].append("ambiguous_field_identity")
            report["auto_mapping_allowed"] = False
    return {
        "fields": reports,
        "manual_intervention": any(r["manual_reasons"] for r in reports),
        "dynamic_behavior": "unverified",
        "execution_authorized": False,
    }


def map_verified(schema, bindings, verified_facts):
    """Explicit field-key -> fact-key binding; fuzzy label similarity is never authority.

    Caller supplies only independently verified/approved facts. Unbound/ambiguous fields
    remain manual. This helper returns review data and cannot fill/upload or submit.
    """
    report = analyze_schema(schema)
    for field, result in zip(schema["fields"], report["fields"], strict=True):
        binding = bindings.get(field.get("key"))
        value = verified_facts.get(binding) if isinstance(binding, str) else None
        result["mapped_value"] = None
        if not result["auto_mapping_allowed"]:
            continue
        if not isinstance(binding, str) or not isinstance(value, str) or not value.strip():
            result["manual_reasons"].append("missing_or_ambiguous_approved_mapping")
        else:
            kind = field.get("type")
            valid = True
            if kind == "email":
                valid = bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value))
            elif kind == "tel":
                valid = bool(re.fullmatch(r"\+?[0-9 ()-]{7,25}", value))
            elif kind == "url":
                try:
                    url = urlsplit(value)
                    valid = (
                        url.scheme == "https"
                        and bool(url.hostname)
                        and not url.username
                        and url.port in {None, 443}
                    )
                except ValueError:
                    valid = False
            elif kind == "date":
                try:
                    valid = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value))
                    date.fromisoformat(value)
                except ValueError:
                    valid = False
            elif kind == "select-one":
                valid = value in [v.get("value") for v in field.get("options", [])]
            if valid:
                result["mapped_value"] = value
            else:
                result["manual_reasons"].append("invalid_approved_value_for_control")
        if result["manual_reasons"]:
            result["auto_mapping_allowed"] = False
    report["manual_intervention"] = any(r["manual_reasons"] for r in report["fields"])
    return report
