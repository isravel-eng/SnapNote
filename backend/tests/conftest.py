
import pytest

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):

    monkeypatch.setattr(
        settings,
        "STORAGE_ROOT",
        str(tmp_path / "storage")
    )

    with TestClient(app) as test_client:
        yield test_client
