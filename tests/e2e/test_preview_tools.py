"""Preview helpers: the error badge (self-check) and click-to-edit."""

import httpx

PAGE = """<!doctype html><html><head><title>t</title></head><body>
<h1 id="title">Hello shop</h1><button class="buy">Buy now</button>
<script>missingFunction();</script></body></html>"""


def project_id(server):
    return httpx.get(server + "/api/projects").json()[0]["id"]


def test_errors_badge_and_click_to_edit(page, server):
    pid = project_id(server)
    httpx.put(f"{server}/api/projects/{pid}/file", json={"path": "index.html", "content": PAGE}).raise_for_status()
    page.locator("#btn-reload").click()

    # The helper in the preview reports the script error: a badge on the Preview tab.
    badge = page.locator("#preview-errors")
    badge.wait_for(state="visible", timeout=10000)
    assert badge.inner_text() == "1"
    assert "missingFunction" in badge.get_attribute("title")

    # Click-to-edit: pick the button inside the app; it lands in the composer as a chip.
    page.locator("#btn-pick").click()
    assert page.locator("#btn-pick").get_attribute("aria-pressed") == "true"
    frame = page.frame_locator("#preview-frame")
    frame.locator("button.buy").click()
    chip = page.locator(".composer .el-chip, .row-input .el-chip, .el-chip").first
    chip.wait_for(timeout=5000)
    assert "Buy now" in chip.inner_text() or "button" in chip.inner_text().lower()
    assert page.locator("#btn-pick").get_attribute("aria-pressed") == "false"
    assert [e for e in page.errors if "missingFunction" not in e] == []  # only the test page's own error
    httpx.delete(f"{server}/api/projects/{pid}/file", params={"path": "index.html"})  # leave the project empty for other tests
