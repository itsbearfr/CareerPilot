"""Local conversation context and safe, task-specific public model prompts.

Public-research prompts exclude private text. Separately authorized typed chat includes
only the typed question and bounded previously shared turns; stored private data is excluded.
Conversation state helps select a source; it never supplies execution authority.
"""

import re
from collections import Counter

PUBLIC_TASKS = {
    "overview": "Explain the work, the explicit requirements, and what is still unknown.",
    "skills": (
        "Explain the technical skills and responsibilities. Separate required from "
        "preferred skills. Do not infer candidate proficiency."
    ),
    "pay": (
        "Explain only compensation, stipend, benefits and candidate fees explicitly "
        "mentioned. If not stated, say unknown; do not estimate pay."
    ),
    "availability": (
        "Explain stated start/end dates, working hours, duration, location and "
        "remote eligibility. Missing terms stay unknown."
    ),
    "eligibility": (
        "Explain mandatory education, graduation, work authorization and experience "
        "requirements. Do not make a candidate eligibility decision."
    ),
    "prepare": (
        "Suggest preparation topics grounded in this job's stated responsibilities. "
        "Clearly label suggestions; do not claim the employer will ask particular questions."
    ),
    "application": (
        "Explain any application instructions or materials stated in this description. "
        "Do not claim to inspect a portal, submit, upload or contact anyone."
    ),
    "shorter": (
        "Summarize this job in a very short, plain-language answer. "
        "Keep the main responsibility and important unknowns."
    ),
}


def focus(question):
    q = question.casefold()
    for name, pattern in [
        ("shorter", r"shorter|simpler|brief|one sentence|summari[sz]e"),
        ("pay", r"\bpay\b|paid|salary|stipend|compensation|fees?\b"),
        ("availability", r"hours?|dates?|start|duration|remote|onsite|location|availability"),
        ("prepare", r"interview|prepare|learn|study|practice"),
        ("eligibility", r"eligib|graduat|education|work authori|visa|degree"),
        ("skills", r"skill|requirements?|responsibilit|technolog|stack"),
        ("application", r"apply|application|submit|upload"),
    ]:
        if re.search(pattern, q):
            return name
    return "overview"


def history(data, conversation_id):
    return [
        row
        for row in data.get("chat", [])
        if row.get("conversation_id", "legacy") == (conversation_id or "legacy")
    ][-8:]


def resolve(question, explicit, catalog, documents, turns):
    """Resolve only known sources. Ambiguity asks rather than choosing a different role."""
    known = {j.get("application_url") for j in catalog} | {
        key for key, d in documents.items() if d.get("kind") == "jd"
    }
    if explicit:
        return (
            (explicit, None)
            if explicit in known
            else (None, "That job is no longer in the saved catalog. Select a current listing.")
        )
    urls = re.findall(r"https?://[^\s<>]+", question)
    if urls:
        matches = [u.rstrip(".,!?)") for u in urls if u.rstrip(".,!?)") in known]
        if len(set(matches)) == 1:
            return matches[0], None
        return (
            None,
            "I can explain a saved listing or a job description you add under My CV. "
            "I haven’t opened or verified this new link.",
        )
    q = question.casefold()
    # Names must match a whole phrase, not a substring (e.g. 'AI' inside 'paid').
    named = [
        j
        for j in catalog
        if len(j.get("company", "")) >= 3
        and re.search(r"(?<!\w)" + re.escape(j["company"].casefold()) + r"(?!\w)", q)
    ]
    if named:
        exact_title = [j for j in named if j.get("title", "").casefold() in q]
        selected = exact_title or named
        keys = list(dict.fromkeys(j.get("application_url") for j in selected))
        if len(keys) == 1:
            return keys[0], None
        return (
            None,
            "I found several roles at that company. Select the exact role from Find internships "
            "so I compare the right description.",
        )
    if turns:
        last = turns[-1].get("answer", {})
        ordinal = re.search(
            r"\b(first|second|third|fourth|fifth|[1-5])\s*(?:one|role|job|option|listing)?\b", q
        )
        choices = last.get("opportunities", [])
        if choices and ordinal and re.search(r"explain|about|one|role|job|option|listing", q):
            number = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4}.get(ordinal[1])
            number = int(ordinal[1]) - 1 if number is None else number
            if number < len(choices) and choices[number].get("application_url") in known:
                return choices[number]["application_url"], None
        previous = last.get("context_id")
        if previous in known and not re.search(
            r"\b(other|different|new)\s+(?:jobs?|roles?|opportunit)|find|search|show.*internships",
            q,
        ):
            return previous, None
    return None, None


def public_payload(job, topic):
    """Only an allowlisted instruction and captured public employer text leave this module."""
    return {
        "question": PUBLIC_TASKS.get(topic, PUBLIC_TASKS["overview"]),
        "sources": [
            {
                "id": "public-job",
                "text": (job["title"] + "\n" + job["description"])[:9000],
                "status": "public_employer_listing",
            }
        ],
    }


def typed_payload(question, turns, public_job=None):
    """Called only after explicit typed-chat authorization. No saved private tool output."""
    return {
        "conversation_mode": "career_advice",
        "question": question,
        "conversation": [
            {"question": t["question"][:3000], "answer": t["answer"]["text"][:3000]}
            for t in turns[-4:]
            if t.get("answer", {}).get("typed_chat_shared") is True
            and t["answer"].get("mode") == "groq"
        ],
        "sources": public_payload(public_job, "overview")["sources"] if public_job else [],
        "instruction": (
            "Be a practical career assistant. Answer naturally using this conversation. "
            "Stored CVs, private profile and email records are not supplied. Never imply access "
            "to them. Advice is not a verification of current vacancies, eligibility or action. "
            "If a required detail is absent, ask one focused question."
        ),
    }


def operational_question(question, has_job=False):
    q = question.casefold()
    # Preparing for an interview on a selected job is not an inbox query.
    if re.search(r"(?:prepare|practice|learn|study).*interview|interview.*(?:prepare|practice)", q):
        return False
    return bool(
        re.search(
            r"(?:my|latest|new|any)\s+(?:updates?|repl|interview|assessment)|"
            r"what happened|catch me up|\b(?:sent|send|sending|emails?|mails?|outreach|campaign|"
            r"budget|follow.?up|contact verification)\b",
            q,
        )
    ) or (not has_job and bool(re.search(r"\b(?:updates?|status|interviews?|assessments?)\b", q)))


def operational_text(question, ops):
    """Useful answers from exact local values, not a model-invented status narrative."""
    q = question.casefold()
    today, remaining = ops.get("accepted_today"), ops.get("outreach_remaining")
    lines = []
    if re.search(r"why|block|ready|not.*send|isn.t.*send|verification", q):
        if ops.get("outreach_stop") is True:
            lines.append("Outreach is paused by its STOP control.")
        elif ops.get("sending_day_allowed", ops.get("weekday_sending_day")) is False:
            lines.append("Today is outside the weekday sending window.")
        elif remaining == 0:
            lines.append("Today’s outreach capacity is fully used or reserved.")
        else:
            lines.append("Available email capacity does not mean a company is cleared for contact.")
        holds = Counter(
            r.get("reason", "")
            for r in ops.get("contact_holds", [])
            if r.get("status") != "verified"
        )
        categories = [
            (
                "public evidence for the exact hiring address is missing",
                ("exact_visible", "no_published"),
            ),
            ("the permitted request budget was exhausted", ("get_limit",)),
            (
                "website access or redirect policy still needs verification",
                ("robots", "redirect", "http_403", "http_401"),
            ),
            ("company or role relevance is not established", ("relevance", "alignment")),
        ]
        parts = []
        for description, codes in categories:
            count = sum(n for reason, n in holds.items() if any(c in reason for c in codes))
            if count:
                parts.append(f"{count} contact checks: {description}")
        if parts:
            lines.append("Recorded holds include " + "; ".join(parts) + ".")
        lines.append(
            "A previously verified contact still needs a fresh source, duplicate and opt-out "
            "check before sending. These records are not a cleared queue."
        )
    elif re.search(r"repl|interview|assessment|response", q):
        messages = ops.get("messages", [])
        lines.append(
            f"There are {len(messages)} messages in this synchronized view, "
            "not a count of all mailbox replies."
        )
        lines.extend(m.get("subject", "Untitled message") for m in messages[:3])
    if today is not None:
        lines.append(
            f"Gmail has accepted {today} email(s) today. That confirms sending, not delivery."
        )
    if remaining is not None:
        lines.append(
            f"{remaining} slot(s) remain in the recorded CareerPilot budget; "
            f"the daily ceiling is {ops.get('effective_ceiling', 'unknown')}, "
            "including follow-ups."
        )
    if not ops.get("fresh_monitoring"):
        lines.append(
            "Reply monitoring is not confirmed current. "
            "Missing replies must not be treated as no reply."
        )
    if ops.get("data_current_through"):
        lines.append("The last recorded cycle was " + ops["data_current_through"] + ".")
    return (
        "\n\n".join(lines)
        or "No current campaign status is available. I can’t confirm sends or available capacity."
    )


def fit_text(explanation):
    reqs = explanation.get("requirements", [])
    supported = list(
        dict.fromkeys(r["value"] for r in reqs if r.get("evidence") == "supported_term")
    )
    missing = list(
        dict.fromkeys(r["value"] for r in reqs if r.get("evidence") == "not_established")
    )
    parts = ["I compared the saved job description with your approved information locally."]
    if supported:
        parts.append(
            "Terms appearing in both: "
            + ", ".join(supported[:10])
            + ". This is text evidence, not proof of proficiency."
        )
    if missing:
        parts.append(
            "Not established by your approved information: "
            + ", ".join(missing[:10])
            + ". I won’t add these to your CV as skills you possess."
        )
    if not supported and not missing:
        parts.append("There isn’t enough extracted skill evidence for a useful comparison yet.")
    parts.append(
        "This comparison does not establish full eligibility. Missing employer terms remain "
        "unknown; they are not automatic rejection reasons."
    )
    return "\n\n".join(parts)
