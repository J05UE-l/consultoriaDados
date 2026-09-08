import httpx
from typing import Optional


class GupyClient:
    _SEARCH_URL = "https://api.gupy.io/api/v1/jobs"

    async def find_jobs(self, company_name: str) -> Optional[list[dict]]:
        params = {"jobName": "", "companyName": company_name, "limit": 20}
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(self._SEARCH_URL, params=params, timeout=10.0)
            if response.status_code != 200:
                return None
            return response.json().get("data", [])
        except Exception:
            return None
