"""The Files panel: folders, new file, rename, delete and keyboard use."""


def rows(page):
    return page.locator("#file-list li[data-path]")


def paths(page):
    return [rows(page).nth(i).get_attribute("data-path") for i in range(rows(page).count())]


def type_name(page, name):
    box = page.locator("input.tree-input")
    box.wait_for()
    box.fill(name)
    box.press("Enter")


def test_folder_file_rename_delete(page):
    page.on("dialog", lambda d: d.accept())
    page.locator(".tab[data-tab=code]").click()

    page.locator("#btn-new-folder").click()
    type_name(page, "css")
    page.wait_for_function("document.querySelector('#file-list li[data-path=\"css\"]')")

    # New file inside the folder from its ⋯ menu; it opens in the editor.
    row = page.locator('#file-list li[data-path="css"]')
    row.hover()
    row.locator(".more").click()
    page.locator(".tree-menu button", has_text="New file").click()
    type_name(page, "con")  # a Windows reserved name is refused inline
    assert "Windows does not allow" in page.locator(".tree-error").inner_text()
    type_name(page, "site.css")
    page.wait_for_function("document.querySelector('#file-list li[data-path=\"css/site.css\"]')")
    page.wait_for_function("document.querySelector('#code-path').textContent === 'css/site.css'", timeout=5000)

    # Rename with F2 from the keyboard.
    page.locator('#file-list li[data-path="css/site.css"]').focus()
    page.keyboard.press("F2")
    type_name(page, "theme.css")
    page.wait_for_function("document.querySelector('#file-list li[data-path=\"css/theme.css\"]')")
    assert "css/site.css" not in paths(page)
    page.wait_for_function("document.querySelector('#code-path').textContent === 'css/theme.css'", timeout=5000)

    # Collapse and expand with the arrow keys.
    folder = page.locator('#file-list li[data-path="css"]')
    folder.focus()
    page.keyboard.press("ArrowLeft")
    page.wait_for_function("!document.querySelector('#file-list li[data-path=\"css/theme.css\"]')")
    assert folder.get_attribute("aria-expanded") == "false"
    page.keyboard.press("ArrowRight")
    page.wait_for_function("document.querySelector('#file-list li[data-path=\"css/theme.css\"]')")

    # Delete the folder (with the file in it).
    page.locator('#file-list li[data-path="css"]').focus()
    page.keyboard.press("Delete")
    page.wait_for_function("!document.querySelector('#file-list li[data-path=\"css\"]')")
    assert not page.errors
