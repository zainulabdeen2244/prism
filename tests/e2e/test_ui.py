"""The main screens in a real browser (see conftest.py for how to run)."""


def test_empty_screen_shows_templates(page):
    cards = page.locator(".templates button")
    assert cards.count() == 4
    assert "Landing page" in cards.first.inner_text()


def test_answer_streams_into_an_interactive_card(page):
    box = page.locator(".row-input textarea")
    box.fill("Hello")
    box.press("Enter")
    page.wait_for_selector(".turn .reply-actions", timeout=20000)
    card = page.locator(".turn .openui-block").first
    page.wait_for_function("document.querySelector('.turn .openui-block')?.childElementCount > 0", timeout=20000)
    assert "What should we build?" in card.inner_text()
    assert card.locator("button").count() == 2
    assert not page.errors


def test_settings_switch_theme_and_show_usage(page):
    page.locator(".foot-btn", has_text="Settings").click()
    dialog = page.locator(".modal[role=dialog]")
    dialog.wait_for()
    assert "usage" in dialog.inner_text().lower()
    dialog.get_by_role("radio", name="Light").click()
    assert page.evaluate("document.documentElement.dataset.theme") == "light"
    dialog.get_by_role("radio", name="Dark").click()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")


def test_phone_width_has_no_sideways_scroll(page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert page.locator(".row-input textarea").is_visible()
