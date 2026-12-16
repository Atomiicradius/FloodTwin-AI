from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from floodtwin.common.paths import repo_root

CLASSB = Path(__file__).resolve().parents[1] / "fixtures" / "classb"


@pytest.fixture()
def classb_root(tmp_path: Path) -> Path:
    """A mini checkout: the real project.yaml plus Role B's class B outputs (snapshot fixture)."""
    (tmp_path / "configs").mkdir()
    shutil.copy(repo_root() / "configs" / "project.yaml", tmp_path / "configs" / "project.yaml")
    shutil.copytree(CLASSB, tmp_path, dirs_exist_ok=True)
    return tmp_path


@pytest.fixture()
def client(classb_root: Path):
    from fastapi.testclient import TestClient

    from floodtwin.api.app import create_app

    return TestClient(create_app(classb_root))
