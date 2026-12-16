"""Local source retrieval; approval/freshness are metadata, never model instructions."""

import re

from app.intelligence.tasks import baseline_extract


def words(text):
    return set(re.findall(r"[a-z][a-z0-9+#.]{1,}", text.casefold()))


def retrieve(question, sources, embedder=None, limit=8):
    terms = words(question)
    scored = [(len(terms & words(s["text"])), s) for s in sources]
    scored.sort(key=lambda x: x[0], reverse=True)
    selected = [s for _, s in scored[:limit]]
    if embedder and selected:
        # Advisory within an already bounded set; not a source of eligibility or counts.
        scores = embedder.compare(question, [s["text"][:18000] for s in selected])
        selected = [
            {**s, "semantic_similarity": round(v, 4)} for s, v in zip(selected, scores, strict=True)
        ]
    return selected


def explain_jd(text, approved_text):
    # Normalize observable headings even when a source flattened HTML into one paragraph.
    text = re.sub(
        r"(About the Role|Key Responsibilities|Qualifications|Preferred(?= Project)"
        r"|Why [^\n?]{1,100}\?)",
        r"\n\1\n",
        text,
    )
    extraction = baseline_extract(text).model_dump()
    # Carry section-level preferred/required context through bullets conservatively.
    mode = "unspecified"
    lines = []
    for line in text.splitlines():
        if re.search(r"preferred|nice.to.have|bonus|differentiators", line, re.I):
            mode = "preferred"
        elif re.search(r"must.have|required|qualifications|requirements", line, re.I):
            mode = "required"
        lines.append((line, mode))
    approved = words(approved_text)
    requirements = []
    for r in extraction["requirements"]:
        if r["kind"] in {"required_skill", "preferred_skill"}:
            contextual = next((m for line, m in lines if r["quote"] in line), "unspecified")
            r["priority"] = "preferred" if contextual == "preferred" else contextual
            r["evidence"] = "supported_term" if words(r["value"]) <= approved else "not_established"
        requirements.append(r)
    unknown = [
        name
        for name, kind in [
            ("compensation", "compensation"),
            ("dates", "date"),
            ("duration", "duration"),
            ("location", "location"),
        ]
        if not any(r["kind"] == kind for r in requirements)
    ]

    def section(start, end):
        match = re.search(start + r"\s*(.*?)(?:" + end + ")", text, re.I | re.S)
        return match.group(1).strip() if match else None

    outline = {
        "employer_and_team": text.split("About the Role")[0].strip()[:1600],
        "role": section(r"About the Role", r"Key Responsibilities|Qualifications|$"),
        "responsibilities": section(r"Key Responsibilities", r"Qualifications|Requirements|$"),
        "required_qualifications": section(r"Qualifications", r"\nPreferred|Why |$"),
        "preferred_qualifications": section(r"\nPreferred", r"Why |$"),
    }
    return {
        "method": "deterministic_source_extraction",
        "requirements": requirements,
        "outline": outline,
        "posting_evidence": [
            {"text": line, "priority": mode} for line, mode in lines if line.strip()
        ][:120],
        "unknown": unknown,
        "full_jd_available": len(text.strip()) >= 200,
        "gap_note": (
            "Missing employer terms alone are not ineligibility. Term overlap "
            "is not proof of proficiency."
        ),
        "next_action": (
            "Review supported experience and unresolved mandatory "
            "requirements; portal automation is parked."
        ),
        "glossary": {
            "RAG": "Retrieve relevant documents before generating an answer.",
            "LLM": "A model that processes and generates language.",
            "Agentic AI": "Software that chooses tools and steps toward a task.",
            "FP&A": "Financial planning and analysis.",
        },
    }
