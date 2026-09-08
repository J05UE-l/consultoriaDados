import httpx
from typing import Optional

_SENIORITY_ORDER = ["CTO", "VP of Engineering", "Head of Engineering", "Co-founder", "Tech Lead"]


class ApolloClient:
    _URL = "https://api.apollo.io/v1/mixed_people/search"

    def __init__(self, api_key: str):
        self._api_key = api_key

    async def find_contact(self, domain: str, target_roles: list[str]) -> Optional[dict]:
        payload = {
            "api_key": self._api_key,
            "q_organization_domains": [domain],
            "person_titles": target_roles,
            "per_page": 10,
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(self._URL, json=payload, timeout=10.0)

        if response.status_code != 200:
            return None

        people = response.json().get("people", [])
        if not people:
            return None

        best = _rank_by_seniority(people)
        return {
            "name": f"{best.get('first_name', '')} {best.get('last_name', '')}".strip(),
            "role": best.get("title"),
            "linkedin_url": best.get("linkedin_url"),
            "email": best.get("email"),
            "email_confidence": _email_confidence(best.get("email_status")),
            "source": "apollo",
        }


def _rank_by_seniority(people: list[dict]) -> dict:
    def rank(p):
        title = p.get("title", "")
        for i, role in enumerate(_SENIORITY_ORDER):
            if role.lower() in title.lower():
                return i
        return len(_SENIORITY_ORDER)
    return min(people, key=rank)


def _email_confidence(status: Optional[str]) -> float:
    return {"verified": 0.95, "likely": 0.70, "unknown": 0.40}.get(status or "", 0.0)
