"""Shared pytest configuration and fixtures for independent QA verification."""

from pathlib import Path
import sys
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
PARSERS_FIXTURES_DIR = FIXTURES_DIR / "parsers"
BACKEND_DIR = REPO_ROOT / "backend"


def backend_available() -> bool:
    """Return True once backend/app/main.py is present."""
    return (BACKEND_DIR / "app" / "main.py").is_file()


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def parsers_fixtures_dir() -> Path:
    return PARSERS_FIXTURES_DIR


@pytest.fixture
def backend_app():
    """Load the FastAPI app when backend implementation is present."""
    if not backend_available():
        pytest.skip("backend/app/main.py not yet implemented")
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.main import app  # type: ignore[import-not-found]

    return app
