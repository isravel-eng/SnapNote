import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.batch_runner import shutdown_runner


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "STORAGE_ROOT",
        str(tmp_path / "storage"),
    )

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def collection_client(tmp_path, monkeypatch):
    """TestClient configured for deterministic inline batch execution."""
    monkeypatch.setattr(settings, "STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "BATCH_EXECUTION_MODE", "inline")
    shutdown_runner()

    with TestClient(app) as test_client:
        yield test_client

    shutdown_runner()
