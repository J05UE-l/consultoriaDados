import json
import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def test_filter_run_returns_202():
    response = client.post("/filter/run", json={"run_id": "run_test_001"})
    assert response.status_code == 202
    assert response.json()["run_id"] == "run_test_001"
    assert response.json()["status"] == "accepted"
