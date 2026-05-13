from typing import Optional

_NEGATIVE_STACK = {
    "Snowflake", "Databricks", "dbt", "Apache Airflow", "Fivetran",
    "Stitch", "Matillion", "Apache Spark", "Prefect", "Dagster", "Meltano",
}
_POSITIVE_STACK = {
    "Metabase", "Power BI", "Looker", "Google Sheets", "Retool",
    "Zapier", "Make", "Amazon Web Services", "Google Cloud", "Microsoft Azure",
}


class WappalyzerClient:
    def __init__(self, playwright_session):
        self._session = playwright_session

    async def detect(self, domain: str) -> Optional[dict]:
        try:
            page = await self._session.new_page()
            html = await self._session.navigate_and_get_content(page, f"https://{domain}")
            await page.close()
            scripts = await self._extract_script_names(html)
            return _classify_stack(scripts, source="wappalyzer")
        except Exception:
            return None

    async def _extract_script_names(self, html: str) -> list[str]:
        return []  # Real implementation: parse HTML for script src and data attrs


def _classify_stack(detected: list[str], source: str) -> dict:
    neg = [t for t in _NEGATIVE_STACK if any(t.lower() in d.lower() for d in detected)]
    pos = [t for t in _POSITIVE_STACK if any(t.lower() in d.lower() for d in detected)]
    return {
        "detected": detected,
        "negative_signals_found": neg,
        "positive_signals_found": pos,
        "data_infrastructure_present": len(neg) > 0,
        "source": source,
    }
