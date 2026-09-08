import pytest
import respx
import httpx
from tests.test_models import VALID_PAYLOAD


@respx.mock
@pytest.mark.asyncio
async def test_post_config_run_returns_202(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(202)
    )
    response = await client.post("/config/run", json=VALID_PAYLOAD)
    assert response.status_code == 202
    assert response.json()["run_id"] == "run_001"


@pytest.mark.asyncio
async def test_post_config_run_returns_422_on_schema_error(client):
    bad_payload = {**VALID_PAYLOAD, "run_id": None}
    response = await client.post("/config/run", json=bad_payload)
    assert response.status_code == 422


@respx.mock
@pytest.mark.asyncio
async def test_post_config_run_returns_409_on_duplicate_run_id(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(202)
    )
    await client.post("/config/run", json=VALID_PAYLOAD)
    response = await client.post("/config/run", json=VALID_PAYLOAD)
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_post_config_run_returns_422_on_business_rule_violation(client):
    import copy
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["llm_context"]["scoring_weights"] = {
        "niche_fit": 0.99,
        "absence_of_data_infrastructure": 0.30,
        "size_fit": 0.20,
        "seniority_of_contact": 0.15,
    }
    response = await client.post("/config/run", json=payload)
    assert response.status_code == 422
