"""Let a local model select evidence IDs; resolve quotations from private source text."""

import re


def excerpts(text, size=360):
    result = []
    for line in text.splitlines():
        remaining = line.strip()
        while remaining:
            end = len(remaining) if len(remaining) <= size else remaining.rfind(" ", 0, size)
            if end <= 0:
                end = size
            quote = remaining[:end].strip()
            if quote:
                result.append(quote)
            remaining = remaining[end:].strip()
    return result


def prepare(payload):
    words = lambda text: set(re.findall(r"[a-z][a-z0-9+#]{1,}", text.lower()))  # noqa: E731
    jd_terms = words(payload["job_description"])
    cv = {}
    sections = []
    for section, text in payload["sections"].items():
        quotes = sorted(excerpts(text), key=lambda q: len(words(q) & jd_terms), reverse=True)[:8]
        choices = []
        for quote in quotes:
            key = f"cv{len(cv)}"
            cv[key] = {"section": section, "quote": quote}
            choices.append({"id": key, "text": quote})
        sections.append({"section": section, "evidence": choices})
    cv_terms = words(" ".join(payload["sections"].values()))
    job_quotes = sorted(
        excerpts(payload["job_description"]),
        key=lambda q: len(words(q) & cv_terms),
        reverse=True,
    )[:24]
    jd = {f"jd{i}": quote for i, quote in enumerate(job_quotes)}
    if not cv or not jd:
        raise ValueError("tailoring_evidence_missing")
    jd_id = {"type": "string", "enum": list(jd)}
    schema = {
        "type": "object",
        "properties": {
            "priorities": {
                "type": "array",
                "minItems": 1,
                "maxItems": len(sections),
                "items": {
                    "type": "object",
                    "properties": {
                        "cv_evidence_id": {"type": "string", "enum": list(cv)},
                        "jd_evidence_id": jd_id,
                    },
                    "required": ["cv_evidence_id", "jd_evidence_id"],
                    "additionalProperties": False,
                },
            },
            "requirements_not_established_ids": {
                "type": "array", "maxItems": 8, "items": jd_id
            },
        },
        "required": ["priorities", "requirements_not_established_ids"],
        "additionalProperties": False,
    }
    request = {
        "instruction": (
            "Rank the CV sections by relevance to this job. Select ONE evidence ID per "
            "section, strongest section first, and a relevant job evidence ID for each. "
            "Do not select multiple CV evidence IDs from the same section. Do not rewrite "
            "or copy quotations; return only IDs. Missing evidence is advisory, not "
            "ineligibility. Leave the missing-requirements list empty when uncertain."
        ),
        "cv_sections": sections,
        "job_evidence": [{"id": key, "text": quote} for key, quote in jd.items()],
    }

    def decode(value):
        priorities = []
        seen = set()
        for item in value["priorities"]:
            selected = cv[item["cv_evidence_id"]]
            job_quote = jd[item["jd_evidence_id"]]
            if selected["section"] in seen:
                continue  # Keep the first ranking/evidence for a repeated section.
            seen.add(selected["section"])
            priorities.append({
                "section": selected["section"],
                "cv_quote": selected["quote"],
                "jd_quote": job_quote,
            })
        return {
            "priorities": priorities,
            "requirements_not_established": [
                jd[key] for key in value["requirements_not_established_ids"]
            ],
        }

    return request, schema, decode
