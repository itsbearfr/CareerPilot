"""Standalone synthetic R5 fixtures for disposable offline sessions."""


def listing(number, **changes):
    row = dict(
        title="Backend Engineering Internship",
        company="Example " + str(number),
        application_url="https://example.invalid/internship/" + str(number),
        source="greenhouse",
        board="synthetic",
        external_id=str(number),
        work_mode="remote",
        location="Jaipur, Rajasthan",
        description="Python FastAPI SQL",
        required_skills=["Python", "SQL", "Redis"],
        countries=["India"],
        graduates=[2028],
        compensation={"amount": 30000, "currency": "INR", "period": "month"},
        duration_months=3,
        posted_at="2026-12-18",
        observed_at="2026-12-22T04:00:00Z",
        matching=[],
    )
    return {**row, **changes}


def catalogue():
    def pay(n, **v):
        return {"amount": n, "currency": "INR", "period": "month", **v}

    return [
        listing("monthly"),
        listing("threshold", title="AI Internship", compensation=pay(25000)),
        listing("low", compensation=pay(24999)),
        listing("unpaid", stipend="unpaid"),
        listing("unknown", compensation=None),
        listing("award", compensation=pay(30000, period="once")),
        listing("annual", compensation=pay(450000, period="year")),
        listing("currency", compensation=pay(30000, currency="USD")),
        listing("US", eligible_countries=["US"]),
        listing("no-region", countries=[]),
        listing("no-year", graduates=[]),
        listing("range", compensation=dict(min=23000, max=27000, currency="INR", period="month")),
        listing("onsite", work_mode="onsite", location="Bengaluru"),
        listing("closed", closed=True),
        listing("excluded"),
        listing("official", title="Backend Python and R Internship", description="Python and R"),
        listing(
            "aggregator",
            company="Example official",
            title="Backend Python and R Internship",
            description="Python and R",
            source="freehire",
            aggregator=True,
            source_label="Synthetic feed",
            is_fixture=False,
            original_available=False,
            upstream="Synthetic upstream",
        ),
        listing("R", title="Statistics Internship", required_skills=["R"], description="R"),
        listing("conflict", eligibility="ineligible"),
    ]


def seed(client):
    profile = "/api/v2/profile"

    def update(method, path, **data):
        res = client.request(method, path, json=data)
        res.raise_for_status()
        return res.json()

    v = update("POST", profile, mode="blank", timezone="Asia/Kolkata")
    claims = [dict(kind="skill", value=t) for t in ("Python", "FastAPI", "SQL")]
    claims.extend(
        [
            dict(kind="graduation_year", value="2028"),
            dict(kind="residence_country", value="India"),
            dict(kind="work_permission", value="India"),
            dict(
                kind="project",
                value="FastAPI search",
                project=dict(description="Python and SQL", technologies=["FastAPI", "SQL"]),
            ),
        ]
    )
    v = update("PUT", profile, expected_version=v["version"], claims=claims)
    v = update(
        "POST",
        profile + "/review",
        expected_version=v["version"],
        decisions=[dict(id=f["id"], action="confirm") for f in v["facts"]],
    )
    return update(
        "PUT",
        "/api/v2/preferences",
        expected_version=v["version"],
        preferences=dict(
            cities=["Jaipur"],
            target_roles=["Backend", "AI"],
            technologies=["Python", "SQL"],
            excluded_companies=["Example excluded"],
            modes=["remote"],
        ),
    )
