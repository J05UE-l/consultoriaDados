import asyncio
import httpx


class TriggerError(Exception):
    pass


async def trigger_reporting_service(
    run_id: str,
    url: str = "http://reporting-service:8006",
    max_retries: int = 3,
) -> None:
    endpoint = f"{url}/report/run"
    delay = 1.0
    async with httpx.AsyncClient() as client:
        for attempt in range(1, max_retries + 1):
            try:
                response = await client.post(endpoint, json={"run_id": run_id}, timeout=10.0)
                if response.status_code == 202:
                    return
            except httpx.RequestError:
                pass
            if attempt < max_retries:
                await asyncio.sleep(delay)
                delay *= 2
    raise TriggerError(f"Reporting service unreachable after {max_retries} attempts")
