import pytest
import httpx
import respx
from trigger import trigger_scraping_service, TriggerError


@respx.mock
@pytest.mark.asyncio
async def test_trigger_sends_post_with_run_id():
    route = respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(202)
    )
    await trigger_scraping_service("run_001", url="http://scraping-service:8001")
    assert route.called
    assert route.calls[0].request.url.path == "/scrape/run"


@respx.mock
@pytest.mark.asyncio
async def test_trigger_retries_on_failure_then_succeeds():
    route = respx.post("http://scraping-service:8001/scrape/run").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(503),
            httpx.Response(202),
        ]
    )
    await trigger_scraping_service("run_001", url="http://scraping-service:8001", max_retries=3)
    assert route.call_count == 3


@respx.mock
@pytest.mark.asyncio
async def test_trigger_raises_after_all_retries_fail():
    respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(503)
    )
    with pytest.raises(TriggerError):
        await trigger_scraping_service(
            "run_001", url="http://scraping-service:8001", max_retries=2
        )
