import json
import shutil
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "registry"


@pytest.fixture
def reg_dir(tmp_path):
    """A copy of the example registry (snapshots and lock included)."""
    dst = tmp_path / "registry"
    shutil.copytree(EXAMPLE, dst)
    return dst


def write_prompt(root: Path, name: str, version: int, meta: dict, body: str):
    d = root / "prompts" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / f"v{version}.j2").write_text("{#- meta " + json.dumps(meta) + " -#}\n" + body, encoding="utf-8")


def write_case(root: Path, name: str, case: str, values: dict):
    d = root / "prompts" / name / "cases"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{case}.json").write_text(json.dumps(values), encoding="utf-8")
