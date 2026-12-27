import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.api.main import create_app


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    root = tmp_path_factory.mktemp("career")
    knowledge = root / "data" / "knowledge"
    knowledge.mkdir(parents=True)
    for source in (ROOT / "data" / "knowledge").glob("sample_*.md"):
        shutil.copyfile(source, knowledge / source.name)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CAREER_COPILOT_DB_PATH", str(root / "test.db"))
        patch.setenv("CAREER_COPILOT_WARMUP_JOBS", "0")
        for name in ("LLM_API_KEY", "LLM_MODEL", "LLM_API_BASE_URL", "LLM_TEMPERATURE", "DEMO_MODE"):
            patch.delenv(name, raising=False)
        yield root


@pytest.fixture(scope="module")
def client(workspace):
    with TestClient(create_app(workspace)) as http:
        yield http
