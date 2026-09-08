import httpx
from typing import Optional


class HunterClient:
    _URL = "https://api.hunter.io/v2/domain-search"

    def __init__(self, api_key: str):
        self._api_key = api_key

    async def find_email(self, domain: str, name: Optional[str] = None) -> Optional[dict]:
        params = {"domain": domain, "api_key": self._api_key, "limit": 10}
        async with httpx.AsyncClient() as client:
            response = await client.get(self._URL, params=params, timeout=10.0)

        if response.status_code != 200:
            return None

        emails = response.json().get("data", {}).get("emails", [])
        if not emails:
            return None

        best = emails[0]
        return {
            "email": best.get("value"),
            "confidence": best.get("confidence", 0) / 100,
            "source": "hunter",
        }
