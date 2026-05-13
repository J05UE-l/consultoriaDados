from jobs.base import BaseJob
from models import CNPJResult


class CNPJJob(BaseJob):
    def __init__(self, receita_federal_client):
        self._client = receita_federal_client

    async def run(self, record: dict, config: dict) -> CNPJResult:
        company = record.get("company", {})
        cnpj_raw = company.get("cnpj")
        if not cnpj_raw:
            return CNPJResult(verified=False)

        data = await self._client.lookup_cnpj(cnpj_raw)
        if not data:
            return CNPJResult(verified=False)

        hard_filters = config.get("guardrails", {}).get("hard_filters", {})
        year_min = hard_filters.get("founded_year_min")
        year_max = hard_filters.get("founded_year_max")
        opening_year = data.get("opening_year")

        year_match = None
        if opening_year and year_min and year_max:
            year_match = year_min <= opening_year <= year_max

        return CNPJResult(
            cnpj=data.get("cnpj"),
            registered_name=data.get("registered_name"),
            opening_date=data.get("opening_date"),
            opening_year=opening_year,
            status=data.get("status"),
            porte=data.get("porte"),
            verified=True,
            founding_year_match=year_match,
            source=data.get("source"),
        )
