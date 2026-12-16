"""Normal browser interactions in offline synthetic employer reconstructions only."""

import hashlib
import os
from contextlib import nullcontext

import pytest
from app.browser.fixtures import resume_bytes
from app.browser.general import GeneralForm
from app.browser.local import ROOT, BrowserBlocked

pytestmark = pytest.mark.browser

HTML = """<!doctype html><script>window.submissions=0</script>
<form onsubmit="event.preventDefault();window.submissions++;
setTimeout(()=>{this.outerHTML='<h1 id=confirmation>Received — SYNTHETIC</h1>'+
'<p id=receipt>SYNTHETIC-42</p>'},250)">
<label for=n>Full name</label><input id=n required>
<label for=r>Resume PDF</label><input id=r type=file accept='.pdf' required>
<button type=button id=country role=combobox aria-label='Location'
aria-controls=options aria-haspopup=listbox aria-required=true
onclick="document.querySelector('#options').hidden=false">Choose</button>
<div role=listbox id=options hidden><button type=button role=option
onclick="document.querySelector('#country').textContent=this.textContent;
this.parentElement.hidden=true">India</button></div>
<button type=submit>Submit application</button></form>"""


@pytest.fixture
def page():
    from playwright.sync_api import sync_playwright

    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        context = b.new_context(offline=True, service_workers="block")
        context.route("**/*", lambda r: r.abort())
        view = context.new_page()
        view.set_content(HTML)
        yield view
        context.close()
        b.close()


def engine(page):
    return GeneralForm(page, {"name": "Synthetic Student", "location": "India"}, guard=nullcontext)


def fill(form):
    raw = resume_bytes("ai")
    return form.fill(
        asset={"name": "Synthetic.pdf", "mimeType": "application/pdf", "buffer": raw},
        expected_asset_hash=hashlib.sha256(raw).hexdigest(),
    )


def test_aria_dropdown_delayed_confirmation_and_single_submit(page):
    form = engine(page)
    preview = fill(form)
    assert page.locator("#country").inner_text() == "India"
    intents = []
    proof = form.submit_once(
        commit_intent=lambda: intents.append(preview["sha256"]),
        confirmation_selector="#confirmation",
        receipt_selector="#receipt",
    )
    assert proof["receipt_id"] == "SYNTHETIC-42"
    assert len(intents) == 1 and page.evaluate("window.submissions") == 1
    with pytest.raises(BrowserBlocked, match="already_attempted"):
        form.submit_once(
            commit_intent=lambda: intents.append("unexpected"),
            confirmation_selector="#confirmation",
            receipt_selector="#receipt",
        )
    assert len(intents) == 1


@pytest.mark.parametrize("change", ["ambiguous", "unlinked", "wrong_value"])
def test_custom_controls_never_guess_options_or_accept_changed_values(page, change):
    if change == "ambiguous":
        page.evaluate(
            "document.querySelector('#options').appendChild("
            "document.querySelector('[role=option]').cloneNode(true))"
        )
    elif change == "unlinked":
        page.locator("#country").evaluate("e=>e.removeAttribute('aria-controls')")
    else:
        page.locator("[role=option]").evaluate(
            "e=>e.setAttribute('onclick',"
            "\"document.querySelector('#country').textContent='Other'\")"
        )
    with pytest.raises(BrowserBlocked):
        fill(engine(page))
    assert page.evaluate("window.submissions") == 0


def test_changed_dropdown_prevents_dispatch_intent(page):
    form = engine(page)
    fill(form)
    page.locator("#country").evaluate("e=>e.textContent='Other'")
    intents = []
    with pytest.raises(BrowserBlocked, match="combobox_value_changed"):
        form.submit_once(
            commit_intent=lambda: intents.append(True),
            confirmation_selector="#confirmation",
            receipt_selector="#receipt",
        )
    assert not intents and page.evaluate("window.submissions") == 0


def test_optional_declaration_is_left_blank_and_unknown_required_question_stops(page):
    extra = """<label for=declaration>I consent to marketing</label>
    <input id=declaration type=checkbox>
    <label for=q>Unverified experience</label><input id=q>"""
    page.locator("form").evaluate("(e,html)=>e.insertAdjacentHTML('afterbegin',html)", extra)
    fill(engine(page))
    assert not page.locator("#declaration").is_checked()
    assert page.locator("#q").input_value() == ""
    page.locator("#q").evaluate("e=>e.setAttribute('aria-required','true')")
    with pytest.raises(BrowserBlocked, match="unsupported_question"):
        fill(engine(page))
    assert page.evaluate("window.submissions") == 0


def test_multistep_preserved_values_and_native_select(page):
    page.set_content("""<form onsubmit="event.preventDefault()">
    <section id=one><label for=n>Full name</label><input id=n required>
    <button type=button onclick="this.remove();document.querySelector('#one').hidden=true;
    document.querySelector('#two').hidden=false">Next</button></section>
    <section id=two hidden><label for=loc>Location</label>
    <select id=loc><option>Choose</option><option value=IN>India</option></select>
    <label for=r>Resume</label><input id=r type=file accept='.pdf'>
    <button type=submit>Submit application</button></section></form>""")
    # Hidden future controls are optional until their step becomes visible. Previously
    # validated native values remain in the DOM for exact final readback.
    preview = fill(engine(page))
    assert preview["steps"][0]["kind"] == "next"
    assert page.locator("#n").input_value() == "Synthetic Student"
    assert page.locator("#loc").input_value() == "IN"
