from jobs.base import BaseJob
from models import TechStackResult

_NEGATIVE_STACK = {
    "Snowflake", "Databricks", "dbt", "Apache Airflow", "Fivetran",
    "Stitch", "Matillion", "Apache Spark", "Prefect", "Dagster", "Meltano",
}
_POSITIVE_STACK = {
    "Metabase", "Power BI", "Looker", "Google Sheets", "Retool",
    "Zapier", "Make", "Amazon Web Services", "Google Cloud", "Microsoft Azure",
}


class TechStackJob(BaseJob):
    def __init__(self, wappalyzer, builtwith):
        self._wappalyzer = wappalyzer
        self._builtwith = builtwith

    async def run(self, record: dict, config: dict) -> TechStackResult:
        domain = record.get("company", {}).get("domain")
        if not domain:
            return TechStackResult()

        result = await self._wappalyzer.detect(domain) if self._wappalyzer else None
        if not result and self._builtwith:
            result = await self._builtwith.detect(domain)

        if not result:
            return TechStackResult()

        return TechStackResult(
            detected=result.get("detected", []),
            negative_signals_found=result.get("negative_signals_found", []),
            positive_signals_found=result.get("positive_signals_found", []),
            data_infrastructure_present=result.get("data_infrastructure_present", False),
            source=result.get("source"),
        )
