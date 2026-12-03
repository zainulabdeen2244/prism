import pytest

from core.sandbox import SandboxError, resolve_safe_path


@pytest.mark.parametrize("bad", ["../x", "a/../../x", "/etc/passwd", "C:/Windows/x", "C:\\Windows", "..\\x", "", "  "])
def test_rejects_escapes(workspace, bad):
    with pytest.raises(SandboxError):
        resolve_safe_path(workspace, bad)


@pytest.mark.parametrize("good", ["index.html", "css/app.css", "./a.js", "a\\b.txt"])
def test_allows_inside(workspace, good):
    p = resolve_safe_path(workspace, good)
    assert workspace.resolve() in p.parents


def test_rejects_symlink_escape(workspace, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    link = workspace / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted on this system")
    with pytest.raises(SandboxError):
        resolve_safe_path(workspace, "link/secret.txt")
