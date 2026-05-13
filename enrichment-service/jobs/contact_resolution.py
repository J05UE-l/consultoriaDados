from jobs.base import BaseJob
from models import ContactResult


class ContactResolutionJob(BaseJob):
    def __init__(self, apollo, hunter, session):
        self._apollo = apollo
        self._hunter = hunter
        self._session = session

    async def run(self, record: dict, config: dict) -> ContactResult:
        domain = record.get("company", {}).get("domain")
        target_roles = config.get("scraping", {}).get("contact_roles", [])

        if not domain:
            return ContactResult()

        contact_data = await self._apollo.find_contact(domain=domain, target_roles=target_roles)
        if contact_data:
            if not contact_data.get("email") and self._hunter:
                hunter_result = await self._hunter.find_email(domain=domain, name=contact_data.get("name"))
                if hunter_result:
                    contact_data["email"] = hunter_result["email"]
                    contact_data["email_confidence"] = hunter_result["confidence"]
            return ContactResult(**contact_data)

        return ContactResult()
