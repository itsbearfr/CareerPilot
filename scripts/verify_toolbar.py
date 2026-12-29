"""Manual toolbar acceptance in an isolated browser. No provider or account required.

Use the temporary browser only. Open reviewed capture on the selected synthetic role.
Choose Capture URL and selected text. Verify that only the role path and Python and SQL
appear. Close the popup. On the practice page, open it again, enter the role
Backend intern, choose the practice action and Cancel. Verify that the field is empty.
Repeat and confirm the fill. Never submit the form. The profile expires automatically.
"""

from benchmark_ingestion import initialize
from extension_profile import isolated_extension


def main():
    private = initialize()
    from playwright.sync_api import sync_playwright

    listing = "https://vacancy.invalid/role?private=removed"
    practice = "http://127.0.0.1:8017/mock/careerpilot"
    blocked = []

    def guard(route):
        url = route.request.url
        if url.startswith("chrome-extension://"):
            return route.continue_()
        if url == listing and route.request.method == "GET":
            return route.fulfill(
                content_type="text/html",
                body="<title>CareerPilot synthetic role</title><h1>Public role</h1>"
                "<span>Python and SQL</span><p>Do not capture this text.</p>",
            )
        if url == practice and route.request.method == "GET":
            return route.fulfill(
                content_type="text/html",
                body="<title>CareerPilot synthetic practice</title><h1>Practice only</h1>"
                '<form><label>Role<input data-careerpilot-practice="role" type="text"></label>'
                "</form><p>Cancel the first fill. Confirm the second. Do not submit.</p>",
            )
        blocked.append(True)
        return route.abort()

    with sync_playwright() as pw, isolated_extension(pw, private, headless=False) as (ctx, _):
        ctx.route("**/*", guard)
        ctx.route_web_socket("**/*", lambda ws: ws.close())
        page = ctx.new_page()
        page.goto(listing + "#fragment")
        page.evaluate("""() => {
            const selection = window.getSelection()
            selection.selectAllChildren(document.querySelector('span'))
        }""")
        print("Review the selection in the toolbar. Practice opens in 120 seconds.", flush=True)
        page.wait_for_timeout(120000)
        page.goto(practice)
        page.evaluate("""() => {
            window.submitted = 0
            document.querySelector('form').onsubmit = e => {e.preventDefault(); window.submitted++}
        }""")
        print("Cancel a fill, then confirm a fill in the practice tab.", flush=True)
        page.wait_for_function(
            "()=>document.querySelector('input').value==='Backend intern'", timeout=180000
        )
        assert not page.evaluate("window.submitted")
        assert not blocked
        print(
            "Verified practice value and zero submissions. Check capture and cancellation visually."
        )


if __name__ == "__main__":
    main()
