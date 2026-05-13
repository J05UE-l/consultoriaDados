from jobs.base import BaseJob
from models import JobPostingsResult

_DATA_ENGINEERING_TITLES = {"data engineer", "analytics engineer", "data platform engineer"}
_DATA_ADJACENT_TITLES = {"data analyst", "bi analyst", "cientista de dados", "data scientist"}
_ENGINEERING_TITLES = {"backend", "software engineer", "devops", "sre", "frontend"}


def _classify_title(title: str) -> str:
    t = title.lower()
    if any(k in t for k in _DATA_ENGINEERING_TITLES):
        return "DATA_ENGINEERING"
    if any(k in t for k in _DATA_ADJACENT_TITLES):
        return "DATA_ADJACENT"
    if any(k in t for k in _ENGINEERING_TITLES):
        return "ENGINEERING"
    return "OTHER"


class JobPostingsJob(BaseJob):
    def __init__(self, gupy_client, session=None):
        self._gupy = gupy_client
        self._session = session

    async def run(self, record: dict, config: dict) -> JobPostingsResult:
        company_name = record.get("company", {}).get("name", "")
        if not company_name:
            return JobPostingsResult()

        postings = await self._gupy.find_jobs(company_name) or []
        titles = [p.get("name", "") for p in postings]
        classified = [_classify_title(t) for t in titles]

        de_count = classified.count("DATA_ENGINEERING")
        da_count = classified.count("DATA_ADJACENT")
        eng_count = classified.count("ENGINEERING")

        return JobPostingsResult(
            total_open_roles=len(postings),
            data_engineering_roles=de_count,
            data_adjacent_roles=da_count,
            engineering_roles=eng_count,
            data_engineering_hiring=de_count > 0,
            sample_postings=titles[:5],
            source="gupy",
        )
