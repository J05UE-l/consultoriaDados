# S02 Scraping Service — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the scraping service that reads the run config, launches an LLM agent per configured source adapter (LinkedIn, Crunchbase, Google), controls a Playwright browser connected to Obscura, normalizes extracted records to a common schema, enforces guardrails, and writes passing records to `raw_records.jsonl`.

**Architecture:** FastAPI trigger endpoint launches async adapter dispatch via `asyncio.gather`. Each adapter runs its own Playwright page and LLM agent loop independently. The normalizer, guardrail checker, and writer are shared utilities called after each adapter completes. No shared state between adapters beyond the config and the output file.

**Tech Stack:** Python 3.12, FastAPI, Playwright (async), httpx, Ollama REST API (via httpx), pytest + pytest-asyncio, respx (HTTP mock), unittest.mock (browser mock)

---

## File Structure

```
scraping-service/
├── Dockerfile
├── requirements.txt
├── config.py                  # Settings from env vars
├── main.py                    # FastAPI app, POST /scrape/run
├── agent.py                   # Ollama agent loop: sends page content, parses tool calls
├── browser.py                 # Playwright session manager, CDP connection to Obscura
├── normalizer.py              # Maps adapter-specific output to common RawRecord schema
├── guardrails.py              # Applies guardrail rules from config to each record
├── writer.py                  # Appends records to raw_records.jsonl or dropped_records.jsonl
├── trigger.py                 # HTTP POST to enrichment service
└── adapters/
    ├── __init__.py
    ├── base.py                # Abstract adapter, defines search() + extract() interface
    ├── crunchbase.py          # Crunchbase adapter implementation
    ├── linkedin.py            # LinkedIn adapter implementation
    └── google.py              # Google search adapter implementation
tests/
├── conftest.py
├── test_config.py
├── test_normalizer.py
├── test_guardrails.py
├── test_writer.py
├── test_agent.py
├── test_trigger.py
└── test_main.py
```

---

## Task 1: Project Scaffolding and Config

**Files:**
- Create: `scraping-service/requirements.txt`
- Create: `scraping-service/Dockerfile`
- Create: `scraping-service/config.py`

- [ ] **Step 1: Create requirements.txt**

```
fastapi==0.111.0
uvicorn[standard]==0.29.0
pydantic==2.7.1
pydantic-settings==2.2.1
playwright==1.44.0
httpx==0.27.0
pytest==8.2.0
pytest-asyncio==0.23.6
respx==0.21.1
```

- [ ] **Step 2: Create Dockerfile**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN playwright install chromium --with-deps
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
```

- [ ] **Step 3: Write failing test for Settings**

```python
# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.obscura_host == "obscura"
    assert s.obscura_port == 9222
    assert s.ollama_host == "ollama"
    assert s.ollama_port == 11434
    assert s.ollama_model == "qwen2.5:14b"
    assert s.enrichment_service_url == "http://enrichment-service:8002"
    assert s.max_concurrency == 5
    assert s.request_delay_ms == 1500
```

- [ ] **Step 4: Run test to verify it fails**

```bash
cd scraping-service
pytest tests/test_config.py -v
```
Expected: `ModuleNotFoundError: No module named 'config'`

- [ ] **Step 5: Create config.py**

```python
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    obscura_host: str = "obscura"
    obscura_port: int = 9222
    ollama_host: str = "ollama"
    ollama_port: int = 11434
    ollama_model: str = "qwen2.5:14b"
    enrichment_service_url: str = "http://enrichment-service:8002"
    max_concurrency: int = 5
    request_delay_ms: int = 1500
    log_level: str = "INFO"

    class Config:
        env_file = ".env"

settings = Settings()
```

- [ ] **Step 6: Run test to verify it passes**

```bash
pytest tests/test_config.py -v
```
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add scraping-service/
git commit -m "feat(s02): scaffold scraping-service with config"
```

---

## Task 2: Data Models (RawRecord Schema)

**Files:**
- Create: `scraping-service/models.py`
- Create: `tests/test_models.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_models.py
from models import RawRecord, ContactInfo, CompanyInfo

def test_raw_record_requires_run_id_and_source():
    record = RawRecord(
        run_id="run_001",
        source="crunchbase",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.8,
        company=CompanyInfo(name="Acme", domain="acme.com"),
        contact=ContactInfo(),
    )
    assert record.run_id == "run_001"
    assert record.source == "crunchbase"
    assert record.contact.name is None

def test_company_info_null_fields_allowed():
    c = CompanyInfo(name=None, domain=None)
    assert c.name is None
    assert c.founded_year is None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_models.py -v
```
Expected: `ModuleNotFoundError: No module named 'models'`

- [ ] **Step 3: Create models.py**

```python
from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class CompanyInfo(BaseModel):
    name: Optional[str] = None
    domain: Optional[str] = None
    location: Optional[str] = None
    founded_year: Optional[int] = None
    founded_year_source: Optional[str] = None
    headcount_range: Optional[str] = None
    niche: Optional[str] = None
    description: Optional[str] = None
    linkedin_url: Optional[str] = None
    funding_stage: Optional[str] = None
    hq_city: Optional[str] = None
    tech_stack_signals: list[str] = []
    recent_job_postings: list[str] = []


class ContactInfo(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    linkedin_url: Optional[str] = None
    email: Optional[str] = None


class RawRecord(BaseModel):
    run_id: str
    source: str
    scraped_at: str
    confidence_score: float
    warnings: list[str] = []
    company: CompanyInfo
    contact: ContactInfo
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_models.py -v
```
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scraping-service/models.py tests/test_models.py
git commit -m "feat(s02): add RawRecord Pydantic models"
```

---

## Task 3: Normalizer

**Files:**
- Create: `scraping-service/normalizer.py`
- Create: `tests/test_normalizer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_normalizer.py
from normalizer import normalize_record
from models import RawRecord


RAW_CRUNCHBASE = {
    "name": "Converta AI",
    "domain": "converta.ai",
    "location": "São Paulo, Brazil",
    "founded": 2019,
    "employees": "11-50",
    "category": "fintech",
    "description": "AI sales.",
    "linkedin": "linkedin.com/company/converta-ai",
    "funding": "Seed",
    "city": "São Paulo",
}


def test_normalizer_maps_crunchbase_fields():
    record = normalize_record(
        raw=RAW_CRUNCHBASE,
        source="crunchbase",
        run_id="run_001",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.8,
    )
    assert isinstance(record, RawRecord)
    assert record.company.name == "Converta AI"
    assert record.company.founded_year == 2019
    assert record.company.headcount_range == "11-50"
    assert record.source == "crunchbase"


def test_normalizer_sets_missing_fields_to_none():
    record = normalize_record(
        raw={"name": "Foo"},
        source="google",
        run_id="run_001",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.5,
    )
    assert record.company.domain is None
    assert record.company.founded_year is None
    assert record.contact.name is None


def test_normalizer_includes_warnings_list():
    record = normalize_record(
        raw={"name": "Bar"},
        source="linkedin",
        run_id="run_001",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.6,
    )
    assert isinstance(record.warnings, list)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_normalizer.py -v
```
Expected: `ModuleNotFoundError: No module named 'normalizer'`

- [ ] **Step 3: Create normalizer.py**

```python
from datetime import datetime, timezone
from models import RawRecord, CompanyInfo, ContactInfo

# Field name mappings per source
_FIELD_MAP = {
    "crunchbase": {
        "name": "name",
        "domain": "domain",
        "location": "location",
        "founded_year": "founded",
        "headcount_range": "employees",
        "niche": "category",
        "description": "description",
        "linkedin_url": "linkedin",
        "funding_stage": "funding",
        "hq_city": "city",
    },
    "linkedin": {
        "name": "name",
        "domain": "website",
        "location": "headquarters",
        "founded_year": "founded_year",
        "headcount_range": "company_size",
        "niche": "industry",
        "description": "about",
        "linkedin_url": "profile_url",
        "hq_city": "city",
    },
    "google": {
        "name": "name",
        "domain": "domain",
        "location": "location",
        "founded_year": "founded_year",
        "headcount_range": "headcount",
        "niche": "niche",
        "description": "description",
        "linkedin_url": "linkedin_url",
    },
}


def normalize_record(
    raw: dict,
    source: str,
    run_id: str,
    scraped_at: str,
    confidence_score: float,
) -> RawRecord:
    mapping = _FIELD_MAP.get(source, {})

    def get(field: str):
        src_key = mapping.get(field, field)
        return raw.get(src_key)

    company = CompanyInfo(
        name=get("name"),
        domain=get("domain"),
        location=get("location"),
        founded_year=_parse_year(get("founded_year")),
        founded_year_source=source if get("founded_year") else None,
        headcount_range=get("headcount_range"),
        niche=get("niche"),
        description=get("description"),
        linkedin_url=get("linkedin_url"),
        funding_stage=get("funding_stage"),
        hq_city=get("hq_city"),
    )

    contact = ContactInfo(
        name=raw.get("contact_name"),
        role=raw.get("contact_role"),
        linkedin_url=raw.get("contact_linkedin"),
        email=raw.get("contact_email"),
    )

    return RawRecord(
        run_id=run_id,
        source=source,
        scraped_at=scraped_at,
        confidence_score=confidence_score,
        company=company,
        contact=contact,
    )


def _parse_year(value) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value)[:4])
    except (ValueError, TypeError):
        return None
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_normalizer.py -v
```
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
git add scraping-service/normalizer.py tests/test_normalizer.py
git commit -m "feat(s02): add normalizer with per-source field mappings"
```

---

## Task 4: Guardrails

**Files:**
- Create: `scraping-service/guardrails.py`
- Create: `tests/test_guardrails.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_guardrails.py
import pytest
from models import RawRecord, CompanyInfo, ContactInfo
from guardrails import apply_guardrails, GuardrailResult


def make_record(**kwargs) -> RawRecord:
    company_kwargs = {
        "name": "Acme", "domain": "acme.com",
        "founded_year": 2020, "founded_year_source": "crunchbase",
        "headcount_range": "51-100", "linkedin_url": "linkedin.com/company/acme",
    }
    company_kwargs.update(kwargs)
    return RawRecord(
        run_id="run_001",
        source="crunchbase",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.8,
        company=CompanyInfo(**company_kwargs),
        contact=ContactInfo(),
    )


GUARDRAIL_CONFIG = {
    "min_confidence_score": 0.7,
    "require_verifiable_founding_date": True,
    "founding_date_accepted_sources": ["crunchbase", "linkedin_about"],
    "require_linkedin_presence": True,
    "reject_if_missing": ["name", "domain", "founded_year", "headcount_range", "linkedin_url"],
    "flag_if_missing": ["niche"],
}


def test_passing_record_is_accepted():
    record = make_record()
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is True
    assert result.drop_reason is None


def test_missing_required_field_drops_record():
    record = make_record(domain=None)
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is False
    assert "domain" in result.drop_reason


def test_low_confidence_score_drops_record():
    record = make_record()
    record = record.model_copy(update={"confidence_score": 0.5})
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is False
    assert "confidence" in result.drop_reason


def test_unverified_founding_date_drops_record():
    record = make_record(founded_year_source="unknown_source")
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is False


def test_missing_linkedin_drops_record():
    record = make_record(linkedin_url=None)
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is False


def test_missing_flag_field_adds_warning():
    record = make_record(niche=None)
    result = apply_guardrails(record, GUARDRAIL_CONFIG)
    assert result.passed is True
    assert any("niche" in w for w in result.warnings)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_guardrails.py -v
```
Expected: `ModuleNotFoundError: No module named 'guardrails'`

- [ ] **Step 3: Create guardrails.py**

```python
from dataclasses import dataclass, field
from models import RawRecord


@dataclass
class GuardrailResult:
    passed: bool
    drop_reason: str | None = None
    warnings: list[str] = field(default_factory=list)


_FIELD_PATH = {
    "name": lambda r: r.company.name,
    "domain": lambda r: r.company.domain,
    "founded_year": lambda r: r.company.founded_year,
    "headcount_range": lambda r: r.company.headcount_range,
    "linkedin_url": lambda r: r.company.linkedin_url,
    "niche": lambda r: r.company.niche,
    "contact_name": lambda r: r.contact.name,
    "contact_role": lambda r: r.contact.role,
}


def apply_guardrails(record: RawRecord, config: dict) -> GuardrailResult:
    warnings: list[str] = []

    if record.confidence_score < config["min_confidence_score"]:
        return GuardrailResult(
            passed=False,
            drop_reason=f"confidence_score {record.confidence_score} below threshold {config['min_confidence_score']}",
        )

    for field_name in config.get("reject_if_missing", []):
        getter = _FIELD_PATH.get(field_name)
        value = getter(record) if getter else None
        if value is None:
            return GuardrailResult(
                passed=False,
                drop_reason=f"required field missing: {field_name}",
            )

    if config.get("require_verifiable_founding_date") and record.company.founded_year is not None:
        accepted = config.get("founding_date_accepted_sources", [])
        if record.company.founded_year_source not in accepted:
            return GuardrailResult(
                passed=False,
                drop_reason=f"founding_year_source '{record.company.founded_year_source}' not in accepted sources",
            )

    if config.get("require_linkedin_presence") and not record.company.linkedin_url:
        return GuardrailResult(
            passed=False,
            drop_reason="linkedin_url missing and require_linkedin_presence is true",
        )

    for field_name in config.get("flag_if_missing", []):
        getter = _FIELD_PATH.get(field_name)
        value = getter(record) if getter else None
        if value is None:
            warnings.append(f"optional field missing: {field_name}")

    return GuardrailResult(passed=True, warnings=warnings)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_guardrails.py -v
```
Expected: 6 PASS

- [ ] **Step 5: Commit**

```bash
git add scraping-service/guardrails.py tests/test_guardrails.py
git commit -m "feat(s02): add guardrail enforcement with drop reasons and warnings"
```

---

## Task 5: Writer

**Files:**
- Create: `scraping-service/writer.py`
- Create: `tests/test_writer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_writer.py
import json
from pathlib import Path
from models import RawRecord, CompanyInfo, ContactInfo
from writer import RecordWriter


def make_record(domain="acme.com") -> RawRecord:
    return RawRecord(
        run_id="run_001",
        source="crunchbase",
        scraped_at="2026-05-12T10:00:00Z",
        confidence_score=0.8,
        company=CompanyInfo(name="Acme", domain=domain),
        contact=ContactInfo(),
    )


def test_writer_appends_to_raw_records_jsonl(tmp_path):
    writer = RecordWriter(run_dir=tmp_path)
    writer.write_passed(make_record())
    writer.write_passed(make_record(domain="beta.com"))
    lines = (tmp_path / "raw_records.jsonl").read_text().strip().split("\n")
    assert len(lines) == 2
    assert json.loads(lines[0])["company"]["domain"] == "acme.com"


def test_writer_appends_drop_to_dropped_records_jsonl(tmp_path):
    writer = RecordWriter(run_dir=tmp_path)
    writer.write_dropped(make_record(), drop_reason="missing domain")
    data = json.loads((tmp_path / "dropped_records.jsonl").read_text().strip())
    assert data["drop_reason"] == "missing domain"
    assert data["drop_stage"] == "scraping"


def test_writer_creates_files_if_not_exist(tmp_path):
    writer = RecordWriter(run_dir=tmp_path)
    writer.write_passed(make_record())
    assert (tmp_path / "raw_records.jsonl").exists()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_writer.py -v
```
Expected: `ModuleNotFoundError: No module named 'writer'`

- [ ] **Step 3: Create writer.py**

```python
import json
from pathlib import Path
from models import RawRecord


class RecordWriter:
    def __init__(self, run_dir: Path | str):
        self._run_dir = Path(run_dir)
        self._raw_path = self._run_dir / "raw_records.jsonl"
        self._dropped_path = self._run_dir / "dropped_records.jsonl"

    def write_passed(self, record: RawRecord) -> None:
        self._append(self._raw_path, record.model_dump(mode="json"))

    def write_dropped(self, record: RawRecord, drop_reason: str) -> None:
        data = record.model_dump(mode="json")
        data["drop_reason"] = drop_reason
        data["drop_stage"] = "scraping"
        self._append(self._dropped_path, data)

    def _append(self, path: Path, data: dict) -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_writer.py -v
```
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
git add scraping-service/writer.py tests/test_writer.py
git commit -m "feat(s02): add record writer for raw and dropped records"
```

---

## Task 6: LLM Agent Loop

**Files:**
- Create: `scraping-service/agent.py`
- Create: `tests/test_agent.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_agent.py
import pytest
import respx
import httpx
from agent import OllamaAgent, AgentResponse


@respx.mock
@pytest.mark.asyncio
async def test_agent_sends_page_content_to_ollama():
    route = respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={
            "message": {
                "role": "assistant",
                "content": '{"company": {"name": "Foo", "domain": "foo.com"}, "confidence_score": 0.8}'
            }
        })
    )
    agent = OllamaAgent(
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
        system_prompt="You are a scraper.",
    )
    response = await agent.extract(page_content="<html>Foo Ltd</html>")
    assert route.called
    assert isinstance(response, AgentResponse)
    assert response.data.get("company", {}).get("name") == "Foo"


@respx.mock
@pytest.mark.asyncio
async def test_agent_returns_empty_on_invalid_json():
    respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={
            "message": {"role": "assistant", "content": "I cannot find any company here."}
        })
    )
    agent = OllamaAgent(
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
        system_prompt="You are a scraper.",
    )
    response = await agent.extract(page_content="<html>nothing</html>")
    assert response.data == {}
    assert response.confidence_score == 0.0
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_agent.py -v
```
Expected: `ModuleNotFoundError: No module named 'agent'`

- [ ] **Step 3: Create agent.py**

```python
import json
import re
from dataclasses import dataclass, field
import httpx


@dataclass
class AgentResponse:
    data: dict = field(default_factory=dict)
    confidence_score: float = 0.0


class OllamaAgent:
    def __init__(self, ollama_url: str, model: str, system_prompt: str):
        self._url = ollama_url
        self._model = model
        self._system_prompt = system_prompt

    async def extract(self, page_content: str) -> AgentResponse:
        payload = {
            "model": self._model,
            "stream": False,
            "messages": [
                {"role": "system", "content": self._system_prompt},
                {
                    "role": "user",
                    "content": (
                        "Extract company information from the following page. "
                        "Return a JSON object with company fields and a confidence_score between 0.0 and 1.0.\n\n"
                        f"{page_content[:8000]}"
                    ),
                },
            ],
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._url}/api/chat", json=payload, timeout=60.0
            )
        content = response.json()["message"]["content"]
        return self._parse_response(content)

    def _parse_response(self, content: str) -> AgentResponse:
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if not match:
            return AgentResponse()
        try:
            data = json.loads(match.group())
            score = float(data.pop("confidence_score", 0.0))
            return AgentResponse(data=data, confidence_score=score)
        except (json.JSONDecodeError, ValueError):
            return AgentResponse()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_agent.py -v
```
Expected: 2 PASS

- [ ] **Step 5: Commit**

```bash
git add scraping-service/agent.py tests/test_agent.py
git commit -m "feat(s02): add Ollama agent loop for page extraction"
```

---

## Task 7: Browser Session Manager

**Files:**
- Create: `scraping-service/browser.py`
- Create: `tests/test_browser.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_browser.py
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from browser import BrowserSession


@pytest.mark.asyncio
async def test_browser_session_connects_to_obscura_cdp():
    mock_page = AsyncMock()
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)
    mock_playwright = MagicMock()
    mock_playwright.chromium.connect_over_cdp = AsyncMock(return_value=mock_browser)

    with patch("browser.async_playwright") as mock_pw_ctx:
        mock_pw_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_playwright)
        mock_pw_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        async with BrowserSession(obscura_host="obscura", obscura_port=9222) as session:
            page = await session.new_page()

    mock_playwright.chromium.connect_over_cdp.assert_called_once_with(
        "ws://obscura:9222"
    )
    assert page == mock_page


@pytest.mark.asyncio
async def test_browser_session_navigate_returns_html():
    mock_page = AsyncMock()
    mock_page.content = AsyncMock(return_value="<html>hello</html>")
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)
    mock_playwright = MagicMock()
    mock_playwright.chromium.connect_over_cdp = AsyncMock(return_value=mock_browser)

    with patch("browser.async_playwright") as mock_pw_ctx:
        mock_pw_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_playwright)
        mock_pw_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        async with BrowserSession(obscura_host="obscura", obscura_port=9222) as session:
            html = await session.navigate_and_get_content(mock_page, "https://example.com")

    assert html == "<html>hello</html>"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_browser.py -v
```
Expected: `ModuleNotFoundError: No module named 'browser'`

- [ ] **Step 3: Create browser.py**

```python
import asyncio
from playwright.async_api import async_playwright, Browser, Page


class BrowserSession:
    def __init__(self, obscura_host: str, obscura_port: int):
        self._cdp_url = f"ws://{obscura_host}:{obscura_port}"
        self._playwright = None
        self._browser: Browser | None = None

    async def __aenter__(self) -> "BrowserSession":
        self._playwright_ctx = async_playwright()
        self._pw = await self._playwright_ctx.__aenter__()
        self._browser = await self._pw.chromium.connect_over_cdp(self._cdp_url)
        return self

    async def __aexit__(self, *args):
        if self._browser:
            await self._browser.close()
        await self._playwright_ctx.__aexit__(*args)

    async def new_page(self) -> Page:
        return await self._browser.new_page()

    async def navigate_and_get_content(self, page: Page, url: str) -> str:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        return await page.content()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_browser.py -v
```
Expected: 2 PASS

- [ ] **Step 5: Commit**

```bash
git add scraping-service/browser.py tests/test_browser.py
git commit -m "feat(s02): add Playwright browser session manager for Obscura CDP"
```

---

## Task 8: Adapter Base and Implementations

**Files:**
- Create: `scraping-service/adapters/__init__.py`
- Create: `scraping-service/adapters/base.py`
- Create: `scraping-service/adapters/crunchbase.py`
- Create: `scraping-service/adapters/linkedin.py`
- Create: `scraping-service/adapters/google.py`

- [ ] **Step 1: Write failing tests for base interface**

```python
# tests/test_adapters.py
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
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_adapters.py -v
```
Expected: `ModuleNotFoundError: No module named 'adapters'`

- [ ] **Step 3: Create adapters/__init__.py and adapters/base.py**

```python
# adapters/__init__.py
```

```python
# adapters/base.py
from abc import ABC, abstractmethod
from agent import OllamaAgent
from browser import BrowserSession


class BaseAdapter(ABC):
    def __init__(self, config: dict, agent: OllamaAgent, session: BrowserSession):
        self._config = config
        self._agent = agent
        self._session = session
        self._max_results = config["scraping"].get("max_results_per_source", 50)

    @abstractmethod
    async def run(self) -> list[dict]:
        """Execute the adapter and return a list of raw extracted dicts."""
        ...

    def _build_search_query(self) -> str:
        niches = " OR ".join(self._config["icp"]["niches"])
        country = self._config["icp"]["geography"]["country"]
        headcount = f"{self._config['icp']['company_size']['headcount_min']}-{self._config['icp']['company_size']['headcount_max']} employees"
        return f"{niches} startup {country} {headcount}"
```

- [ ] **Step 4: Create adapters/crunchbase.py**

```python
import asyncio
from adapters.base import BaseAdapter


class CrunchbaseAdapter(BaseAdapter):
    _BASE_URL = "https://www.crunchbase.com"

    async def run(self) -> list[dict]:
        results = []
        page = await self._session.new_page()
        query = self._build_search_query()
        search_url = f"{self._BASE_URL}/search/companies?q={query.replace(' ', '+')}"

        try:
            html = await self._session.navigate_and_get_content(page, search_url)
            company_urls = await self._extract_company_urls(page, html)

            for url in company_urls[: self._max_results]:
                company_html = await self._session.navigate_and_get_content(page, url)
                response = await self._agent.extract(company_html)
                if response.confidence_score > 0 and response.data:
                    response.data["_source_url"] = url
                    response.data["_confidence"] = response.confidence_score
                    results.append(response.data)
                await asyncio.sleep(0.1)
        finally:
            await page.close()

        return results

    async def _extract_company_urls(self, page, html: str) -> list[str]:
        links = await page.evaluate(
            """() => Array.from(document.querySelectorAll('a[href*="/organization/"]'))
                .map(a => a.href).slice(0, 100)"""
        )
        return [l for l in links if "/organization/" in l]
```

- [ ] **Step 5: Create adapters/linkedin.py**

```python
import asyncio
from adapters.base import BaseAdapter


class LinkedInAdapter(BaseAdapter):
    _BASE_URL = "https://www.linkedin.com"

    async def run(self) -> list[dict]:
        results = []
        page = await self._session.new_page()
        query = self._build_search_query()
        search_url = f"{self._BASE_URL}/search/results/companies/?keywords={query.replace(' ', '%20')}"

        try:
            html = await self._session.navigate_and_get_content(page, search_url)
            company_urls = await self._extract_company_urls(page)

            for url in company_urls[: self._max_results]:
                company_html = await self._session.navigate_and_get_content(page, url)
                response = await self._agent.extract(company_html)
                if response.confidence_score > 0 and response.data:
                    response.data["profile_url"] = url
                    response.data["_confidence"] = response.confidence_score
                    results.append(response.data)
                await asyncio.sleep(0.1)
        finally:
            await page.close()

        return results

    async def _extract_company_urls(self, page) -> list[str]:
        return await page.evaluate(
            """() => Array.from(document.querySelectorAll('a[href*="/company/"]'))
                .map(a => a.href).slice(0, 100)"""
        )
```

- [ ] **Step 6: Create adapters/google.py**

```python
import asyncio
from adapters.base import BaseAdapter


class GoogleAdapter(BaseAdapter):
    _BASE_URL = "https://www.google.com"

    async def run(self) -> list[dict]:
        results = []
        page = await self._session.new_page()
        query = f'site:linkedin.com/company {self._build_search_query()}'
        search_url = f"{self._BASE_URL}/search?q={query.replace(' ', '+')}"

        try:
            html = await self._session.navigate_and_get_content(page, search_url)
            company_urls = await self._extract_linkedin_urls(page)

            for url in company_urls[: self._max_results]:
                company_html = await self._session.navigate_and_get_content(page, url)
                response = await self._agent.extract(company_html)
                if response.confidence_score > 0 and response.data:
                    response.data["linkedin_url"] = url
                    response.data["_confidence"] = response.confidence_score
                    results.append(response.data)
                await asyncio.sleep(0.1)
        finally:
            await page.close()

        return results

    async def _extract_linkedin_urls(self, page) -> list[str]:
        return await page.evaluate(
            """() => Array.from(document.querySelectorAll('a'))
                .map(a => a.href)
                .filter(h => h.includes('linkedin.com/company'))
                .slice(0, 50)"""
        )
```

- [ ] **Step 7: Run adapter tests**

```bash
pytest tests/test_adapters.py -v
```
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add scraping-service/adapters/ tests/test_adapters.py
git commit -m "feat(s02): add adapter base class and crunchbase/linkedin/google implementations"
```

---

## Task 9: Trigger and FastAPI Entry Point

**Files:**
- Create: `scraping-service/trigger.py`
- Create: `scraping-service/main.py`

- [ ] **Step 1: Create trigger.py (same pattern as S01)**

```python
import asyncio
import httpx


class TriggerError(Exception):
    pass


async def trigger_enrichment_service(
    run_id: str,
    url: str = "http://enrichment-service:8002",
    max_retries: int = 3,
) -> None:
    endpoint = f"{url}/enrich/run"
    payload = {"run_id": run_id}
    delay = 1.0

    async with httpx.AsyncClient() as client:
        for attempt in range(1, max_retries + 1):
            try:
                response = await client.post(endpoint, json=payload, timeout=10.0)
                if response.status_code == 202:
                    return
            except httpx.RequestError:
                pass
            if attempt < max_retries:
                await asyncio.sleep(delay)
                delay *= 2

    raise TriggerError(f"Enrichment service unreachable after {max_retries} attempts")
```

- [ ] **Step 2: Create main.py**

```python
import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from config import settings
from agent import OllamaAgent
from browser import BrowserSession
from normalizer import normalize_record
from guardrails import apply_guardrails
from writer import RecordWriter
from trigger import trigger_enrichment_service, TriggerError
from adapters.crunchbase import CrunchbaseAdapter
from adapters.linkedin import LinkedInAdapter
from adapters.google import GoogleAdapter

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Scraping Service")

_ADAPTER_MAP = {
    "crunchbase": CrunchbaseAdapter,
    "linkedin": LinkedInAdapter,
    "google": GoogleAdapter,
}


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/scrape/run", status_code=202)
async def scrape_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config_path = run_dir / "run_config.json"
    config = json.loads(config_path.read_text())

    writer = RecordWriter(run_dir=run_dir)
    system_prompt = _build_system_prompt(config)
    sources = config["scraping"]["sources"]

    ollama_url = f"http://{settings.ollama_host}:{settings.ollama_port}"
    agent = OllamaAgent(
        ollama_url=ollama_url,
        model=settings.ollama_model,
        system_prompt=system_prompt,
    )

    async with BrowserSession(
        obscura_host=settings.obscura_host,
        obscura_port=settings.obscura_port,
    ) as session:
        tasks = [
            _ADAPTER_MAP[src](config=config, agent=agent, session=session).run()
            for src in sources
            if src in _ADAPTER_MAP
        ]
        all_results = await asyncio.gather(*tasks, return_exceptions=True)

    scraped_at = datetime.now(timezone.utc).isoformat()

    for source, results in zip(sources, all_results):
        if isinstance(results, Exception):
            logger.error("Adapter %s failed: %s", source, results)
            continue
        for raw in results:
            confidence = raw.pop("_confidence", 0.5)
            record = normalize_record(
                raw=raw,
                source=source,
                run_id=run_id,
                scraped_at=scraped_at,
                confidence_score=confidence,
            )
            guardrail_result = apply_guardrails(
                record, config["guardrails"]
            )
            if guardrail_result.passed:
                record.warnings.extend(guardrail_result.warnings)
                writer.write_passed(record)
            else:
                writer.write_dropped(record, drop_reason=guardrail_result.drop_reason)

    try:
        await trigger_enrichment_service(run_id=run_id, url=settings.enrichment_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger enrichment service: %s", e)


def _build_system_prompt(config: dict) -> str:
    ctx = config["llm_context"]
    return (
        f"Objective: {ctx['objective']}\n"
        f"Persona: {ctx['persona']}\n"
        f"Positive signals: {', '.join(ctx['positive_signals'])}\n"
        f"Negative signals: {', '.join(ctx['negative_signals'])}\n"
        "Return a JSON object with company fields and a confidence_score (0.0–1.0)."
    )
```

- [ ] **Step 3: Run all tests**

```bash
pytest tests/ -v
```
Expected: all PASS

- [ ] **Step 4: Commit**

```bash
git add scraping-service/trigger.py scraping-service/main.py
git commit -m "feat(s02): wire FastAPI endpoint, complete scraping-service"
```

---

## Self-Review

**Spec coverage:**
- Read run config → `_run_pipeline` in main.py
- LLM agent initialization from llm_context → `_build_system_prompt` + `OllamaAgent`
- Adapter dispatch with asyncio.gather → `_run_pipeline`
- Playwright → Obscura CDP → `BrowserSession`
- Per-adapter rate limiting → sleep in adapter `run()` methods
- Normalization to common schema → `normalizer.py`
- Guardrail enforcement → `guardrails.py`
- Write to raw_records.jsonl + dropped_records.jsonl → `writer.py`
- Trigger Service 03 → `trigger.py`

**Placeholder scan:** None found.

**Type consistency:** `RawRecord` defined in models.py, used consistently in normalizer, guardrails, writer. `OllamaAgent` and `BrowserSession` defined in task 6/7, used in adapter base and main.py.
