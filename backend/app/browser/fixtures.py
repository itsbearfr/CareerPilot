"""Deterministic, non-personal portal fixtures; not production ATS adapters."""

from html import escape

PORTALS = {"greenhouse", "lever", "ashby"}
GATES = {"none", "captcha", "otp", "authentication", "unsupported", "assessment"}
ORIGIN = "http://127.0.0.1:47835"


def resume_bytes(family):
    if family not in {"ai", "sde"}:
        raise ValueError("unsupported_resume_family")
    stream = f"BT /F1 12 Tf 30 100 Td (SYNTHETIC {family.upper()} RESUME - NOT A PERSON) Tj ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 200] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
    ]
    raw = b"%PDF-1.4\n"
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(raw))
        raw += f"{i} 0 obj\n{obj}\nendobj\n".encode()
    start = len(raw)
    raw += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    raw += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    raw += f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    return raw


def portal_html(style, gate="none", manual=False):
    if style not in PORTALS or gate not in GATES:
        raise ValueError("unsupported_local_fixture")
    gate_html = {
        "none": "",
        "captcha": '<div class="g-recaptcha">CAPTCHA requires a person</div>',
        "otp": '<input autocomplete="one-time-code" aria-label="Verification code">',
        "authentication": '<input type="password" aria-label="Password">',
        "unsupported": '<iframe title="Unsupported embedded application"></iframe>',
        "assessment": "<div data-assessment>Technical assessment: candidate must participate</div>",
    }[gate]
    fields = [
        ('<input id="name" name="full_name" required>', "Full name"),
        ('<textarea id="tools" name="tools" required></textarea>', "What tools do you use?"),
        (
            '<select id="degree" name="degree" required><option value="">Choose</option>'
            '<option value="BTech">BTech</option><option value="MSc">MSc</option></select>',
            "Degree",
        ),
        ('<input id="resume" name="resume" type="file" accept=".pdf" required>', "Resume"),
    ]
    if manual:
        fields += [
            ('<input id="consent" name="consent" type="checkbox" required>', "I consent"),
            ('<textarea id="why" name="why" required></textarea>', "Why this company?"),
        ]
    form = []
    for field, label in fields:
        key = field.split('id="')[1].split('"')[0]
        if style == "greenhouse":
            form.append(f'<div class="field"><label for="{key}">{label}</label>{field}</div>')
        elif style == "lever":
            form.append(f'<div class="application-question"><label>{label}{field}</label></div>')
        else:
            form.append(field.replace(f'id="{key}"', f'id="{key}" aria-label="{label}"'))
    return (
        '<!doctype html><html><head><meta charset="utf-8"><title>Local application fixture</title>'
        '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; '
        "style-src &#39;unsafe-inline&#39;; form-action &#39;none&#39;; "
        'connect-src &#39;none&#39;">'
        "</head><body><h1>SYNTHETIC LOCAL PORTAL — "
        + escape(style)
        + "</h1><p>No employer connection, no personal information.</p>"
        + gate_html
        + '<form action="/disabled-submit" method="post" enctype="multipart/form-data">'
        + "".join(form)
        + '<button type="submit">Submit application (disabled by policy)</button>'
        + "</form></body></html>"
    )
