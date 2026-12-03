import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.skills import SkillLibrary  # noqa: E402
from tools.base import ToolContext  # noqa: E402


@pytest.fixture
def workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    return ws


@pytest.fixture
def ctx(workspace):
    return ToolContext(workspace=workspace, skills=SkillLibrary(ROOT / "skills"))
