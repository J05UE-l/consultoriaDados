import pytest
from unittest.mock import AsyncMock
from jobs.contact_resolution import ContactResolutionJob
from models import ContactResult


@pytest.mark.asyncio
async def test_job_returns_apollo_contact_when_found():
    apollo = AsyncMock()
    apollo.find_contact = AsyncMock(return_value={
        "name": "Ana Lima", "role": "CTO",
        "email": "ana@acme.com", "email_confidence": 0.95,
        "linkedin_url": None, "source": "apollo",
    })
    job = ContactResolutionJob(apollo=apollo, hunter=AsyncMock(), session=None)
    result = await job.run({"company": {"domain": "acme.com"}}, config={"scraping": {"contact_roles": ["CTO"]}})
    assert isinstance(result, ContactResult)
    assert result.name == "Ana Lima"
    assert result.source == "apollo"


@pytest.mark.asyncio
async def test_job_falls_back_to_hunter_when_apollo_returns_no_email():
    apollo = AsyncMock()
    apollo.find_contact = AsyncMock(return_value={
        "name": "Ana Lima", "role": "CTO",
        "email": None, "email_confidence": 0.0,
        "linkedin_url": None, "source": "apollo",
    })
    hunter = AsyncMock()
    hunter.find_email = AsyncMock(return_value={"email": "ana@acme.com", "confidence": 0.9, "source": "hunter"})
    job = ContactResolutionJob(apollo=apollo, hunter=hunter, session=None)
    result = await job.run({"company": {"domain": "acme.com"}}, config={"scraping": {"contact_roles": ["CTO"]}})
    assert result.email == "ana@acme.com"
    assert result.email_confidence == 0.9


@pytest.mark.asyncio
async def test_job_returns_empty_contact_when_all_sources_fail():
    apollo = AsyncMock()
    apollo.find_contact = AsyncMock(return_value=None)
    hunter = AsyncMock()
    hunter.find_email = AsyncMock(return_value=None)
    job = ContactResolutionJob(apollo=apollo, hunter=hunter, session=None)
    result = await job.run({"company": {"domain": "acme.com"}}, config={"scraping": {"contact_roles": ["CTO"]}})
    assert isinstance(result, ContactResult)
    assert result.name is None
