import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from adapters.crunchbase import CrunchbaseAdapter
from adapters.linkedin import LinkedInAdapter
from adapters.google import GoogleAdapter
from agent import OllamaAgent
from models import RawRecord


MOCK_CONFIG = {
    "run_id": "run_001",
    "icp": {
        "niches": ["fintech"],
        "geography": {"country": "Brazil"},
        "company_size": {"headcount_min": 40, "headcount_max": 100},
    },
    "scraping": {"max_results_per_source": 2, "contact_roles": ["CTO"]},
    "guardrails": {
        "min_confidence_score": 0.5,
        "require_verifiable_founding_date": False,
        "founding_date_accepted_sources": [],
        "require_linkedin_presence": False,
        "reject_if_missing": [],
        "flag_if_missing": [],
    },
}


@pytest.mark.asyncio
async def test_crunchbase_adapter_returns_raw_list():
    mock_agent = AsyncMock(spec=OllamaAgent)
    mock_agent.extract = AsyncMock(return_value=MagicMock(
        data={"name": "Fintech Co", "domain": "fintech.co", "employees": "51-100"},
        confidence_score=0.85,
    ))
    mock_session = AsyncMock()
    mock_page = AsyncMock()
    mock_session.new_page = AsyncMock(return_value=mock_page)
    mock_session.navigate_and_get_content = AsyncMock(return_value="<html>company page</html>")

    adapter = CrunchbaseAdapter(config=MOCK_CONFIG, agent=mock_agent, session=mock_session)
    results = await adapter.run()

    assert isinstance(results, list)
    assert all(isinstance(r, dict) for r in results)
