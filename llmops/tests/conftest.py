import shutil
from pathlib import Path

import pytest

from registry.db import make_sessionmaker
from registry.labels import FileLabelStore

APP_PROMPTS = Path(__file__).resolve().parents[2] / "ai-application" / "prompts"


@pytest.fixture
def prompts(tmp_path: Path) -> Path:
    """A private copy of the AI application's prompts: tests never touch the real files."""
    dst = tmp_path / "prompts"
    shutil.copytree(APP_PROMPTS, dst)
    return dst


@pytest.fixture
def store(prompts: Path) -> FileLabelStore:
    return FileLabelStore(prompts)


@pytest.fixture
def sessions(tmp_path: Path):
    return make_sessionmaker(f"sqlite:///{tmp_path / 'llmops.db'}")


@pytest.fixture
def db(sessions):
    with sessions() as session:
        yield session
