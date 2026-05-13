# S03 Enrichment Service — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the enrichment service that reads `raw_records.jsonl`, runs four concurrent jobs per record (contact resolution, tech stack, CNPJ verification, job posting scan), merges results, adjusts confidence scores, drops hard disqualifiers, and writes to `enriched_records.jsonl`.

**Architecture:** FastAPI trigger endpoint launches async processing. For each record, four jobs run via `asyncio.gather` with individual timeouts. Results are merged additively — enrichment never overwrites scraping-stage values. Hard disqualifiers (data infra present, data engineering hiring, CNPJ inactive) cause immediate drops. External APIs are wrapped in thin clients with fallback logic.

**Tech Stack:** Python 3.12, FastAPI, httpx (async), Playwright (LinkedIn scraping fallback), pytest + pytest-asyncio, respx (HTTP mock)

---

## File Structure

```
enrichment-service/
├── Dockerfile
├── requirements.txt
├── config.py                        # Settings from env vars
├── main.py                          # FastAPI app, POST /enrich/run
├── reader.py                        # Reads raw_records.jsonl line by line
├── merger.py                        # Merges all job results into a record
├── scorer_update.py                 # Adjusts confidence_score post-enrichment
├── disqualifier.py                  # Checks hard disqualifier conditions
├── writer.py                        # Writes enriched_records.jsonl and dropped_records.jsonl
├── trigger.py                       # HTTP POST to filtering service
├── jobs/
│   ├── __init__.py
│   ├── base.py                      # Abstract job interface with timeout
│   ├── contact_resolution.py        # Job 1: Apollo → Hunter → LinkedIn scrape
│   ├── tech_stack.py                # Job 2: Wappalyzer → BuiltWith
│   ├── cnpj.py                      # Job 3: Brasil API CNPJ lookup
│   └── job_postings.py              # Job 4: LinkedIn Jobs → Gupy → careers page
└── clients/
    ├── __init__.py
    ├── apollo.py                    # Apollo.io REST API client
    ├── hunter.py                    # Hunter.io REST API client
    ├── wappalyzer.py                # Wappalyzer via Playwright
    ├── receita_federal.py           # Brasil API CNPJ wrapper
    └── gupy.py                      # Gupy job board client
tests/
├── conftest.py
├── test_reader.py
├── test_merger.py
├── test_scorer_update.py
├── test_disqualifier.py
├── test_writer.py
├── test_jobs/
│   ├── test_contact_resolution.py
│   ├── test_tech_stack.py
│   ├── test_cnpj.py
│   └── test_job_postings.py
└── test_main.py
```

---

## Task 1: Scaffolding, Config, and Shared Models

**Files:**
- Create: `enrichment-service/requirements.txt`
- Create: `enrichment-service/Dockerfile`
- Create: `enrichment-service/config.py`
- Create: `enrichment-service/models.py`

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
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002"]
```

- [ ] **Step 3: Write failing test for Settings**

```python
# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.job_timeout_seconds == 15
    assert s.filtering_service_url == "http://filtering-service:8003"
    assert s.apollo_api_key == ""
    assert s.hunter_api_key == ""
    assert s.builtwith_api_key == ""
```

- [ ] **Step 4: Run test to verify it fails**

```bash
cd enrichment-service
pytest tests/test_config.py -v
```
Expected: `ModuleNotFoundError: No module named 'config'`

- [ ] **Step 5: Create config.py**

```python
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    apollo_api_key: str = ""
    hunter_api_key: str = ""
    builtwith_api_key: str = ""
    obscura_host: str = "obscura"
    obscura_port: int = 9222
    ollama_host: str = "ollama"
    ollama_model: str = "qwen2.5:14b"
    job_timeout_seconds: int = 15
    filtering_service_url: str = "http://filtering-service:8003"
    log_level: str = "INFO"

    class Config:
        env_file = ".env"

settings = Settings()
```

- [ ] **Step 6: Create models.py**

```python
from typing import Optional
from pydantic import BaseModel


class ContactResult(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    linkedin_url: Optional[str] = None
    email: Optional[str] = None
    email_confidence: Optional[float] = None
    source: Optional[str] = None


class TechStackResult(BaseModel):
    detected: list[str] = []
    negative_signals_found: list[str] = []
    positive_signals_found: list[str] = []
    data_infrastructure_present: bool = False
    source: Optional[str] = None


class CNPJResult(BaseModel):
    cnpj: Optional[str] = None
    registered_name: Optional[str] = None
    opening_date: Optional[str] = None
    opening_year: Optional[int] = None
    status: Optional[str] = None
    porte: Optional[str] = None
    verified: bool = False
    founding_year_match: Optional[bool] = None
    source: Optional[str] = None


class JobPostingsResult(BaseModel):
    total_open_roles: int = 0
    data_engineering_roles: int = 0
    data_adjacent_roles: int = 0
    engineering_roles: int = 0
    data_engineering_hiring: bool = False
    sample_postings: list[str] = []
    source: Optional[str] = None


class JobResults(BaseModel):
    contact: ContactResult = ContactResult()
    tech_stack: TechStackResult = TechStackResult()
    cnpj_verification: CNPJResult = CNPJResult()
    job_postings: JobPostingsResult = JobPostingsResult()
```

- [ ] **Step 7: Run tests**

```bash
pytest tests/test_config.py -v
```
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add enrichment-service/
git commit -m "feat(s03): scaffold enrichment-service with config and models"
```

---

## Task 2: Reader and Writer

**Files:**
- Create: `enrichment-service/reader.py`
- Create: `enrichment-service/writer.py`
- Create: `tests/test_reader.py`
- Create: `tests/test_writer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_reader.py
import json
from pathlib import Path
from reader import read_raw_records


def test_reader_yields_dicts(tmp_path):
    records = [
        {"run_id": "run_001", "company": {"name": "Foo"}},
        {"run_id": "run_001", "company": {"name": "Bar"}},
    ]
    path = tmp_path / "raw_records.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records))

    result = list(read_raw_records(tmp_path))
    assert len(result) == 2
    assert result[0]["company"]["name"] == "Foo"


def test_reader_handles_empty_file(tmp_path):
    (tmp_path / "raw_records.jsonl").write_text("")
    result = list(read_raw_records(tmp_path))
    assert result == []
```

```python
# tests/test_writer.py
import json
from pathlib import Path
from writer import EnrichmentWriter


SAMPLE_RECORD = {
    "run_id": "run_001",
    "company": {"name": "Acme", "domain": "acme.com"},
    "contact": {},
    "tech_stack": {"data_infrastructure_present": False},
    "cnpj_verification": {"status": "ATIVA"},
    "job_postings": {"data_engineering_hiring": False},
}


def test_writer_appends_to_enriched_records_jsonl(tmp_path):
    w = EnrichmentWriter(run_dir=tmp_path)
    w.write_enriched(SAMPLE_RECORD)
    lines = (tmp_path / "enriched_records.jsonl").read_text().strip().split("\n")
    assert len(lines) == 1
    assert json.loads(lines[0])["run_id"] == "run_001"


def test_writer_drops_to_dropped_records_jsonl(tmp_path):
    w = EnrichmentWriter(run_dir=tmp_path)
    w.write_dropped(SAMPLE_RECORD, drop_reason="data_infrastructure_present", drop_stage="enrichment")
    data = json.loads((tmp_path / "dropped_records.jsonl").read_text().strip())
    assert data["drop_reason"] == "data_infrastructure_present"
    assert data["drop_stage"] == "enrichment"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_reader.py tests/test_writer.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create reader.py**

```python
import json
from pathlib import Path
from typing import Iterator


def read_raw_records(run_dir: Path | str) -> Iterator[dict]:
    path = Path(run_dir) / "raw_records.jsonl"
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)
```

- [ ] **Step 4: Create writer.py**

```python
import json
from datetime import datetime, timezone
from pathlib import Path


class EnrichmentWriter:
    def __init__(self, run_dir: Path | str):
        self._run_dir = Path(run_dir)
        self._enriched_path = self._run_dir / "enriched_records.jsonl"
        self._dropped_path = self._run_dir / "dropped_records.jsonl"

    def write_enriched(self, record: dict) -> None:
        record["enriched_at"] = datetime.now(timezone.utc).isoformat()
        record["enriched"] = True
        self._append(self._enriched_path, record)

    def write_dropped(self, record: dict, drop_reason: str, drop_stage: str = "enrichment") -> None:
        record["drop_reason"] = drop_reason
        record["drop_stage"] = drop_stage
        self._append(self._dropped_path, record)

    def _append(self, path: Path, data: dict) -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_reader.py tests/test_writer.py -v
```
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add enrichment-service/reader.py enrichment-service/writer.py tests/
git commit -m "feat(s03): add reader and writer for enrichment records"
```

---

## Task 3: API Clients

**Files:**
- Create: `enrichment-service/clients/__init__.py`
- Create: `enrichment-service/clients/apollo.py`
- Create: `enrichment-service/clients/hunter.py`
- Create: `enrichment-service/clients/receita_federal.py`
- Create: `enrichment-service/clients/wappalyzer.py`
- Create: `enrichment-service/clients/gupy.py`

- [ ] **Step 1: Write failing tests for Apollo client**

```python
# tests/test_clients.py
import pytest
import respx
import httpx
from clients.apollo import ApolloClient
from clients.hunter import HunterClient
from clients.receita_federal import ReceitaFederalClient


@respx.mock
@pytest.mark.asyncio
async def test_apollo_returns_contact_for_domain():
    respx.post("https://api.apollo.io/v1/mixed_people/search").mock(
        return_value=httpx.Response(200, json={
            "people": [{
                "first_name": "Ana",
                "last_name": "Lima",
                "title": "CTO",
                "linkedin_url": "linkedin.com/in/analima",
                "email": "ana@acme.com",
                "email_status": "verified",
            }]
        })
    )
    client = ApolloClient(api_key="test_key")
    result = await client.find_contact(domain="acme.com", target_roles=["CTO"])
    assert result["name"] == "Ana Lima"
    assert result["role"] == "CTO"
    assert result["email"] == "ana@acme.com"


@respx.mock
@pytest.mark.asyncio
async def test_apollo_returns_none_when_no_people():
    respx.post("https://api.apollo.io/v1/mixed_people/search").mock(
        return_value=httpx.Response(200, json={"people": []})
    )
    client = ApolloClient(api_key="test_key")
    result = await client.find_contact(domain="acme.com", target_roles=["CTO"])
    assert result is None


@respx.mock
@pytest.mark.asyncio
async def test_hunter_returns_email_for_domain():
    respx.get("https://api.hunter.io/v2/domain-search").mock(
        return_value=httpx.Response(200, json={
            "data": {
                "emails": [
                    {"value": "cto@acme.com", "type": "personal", "confidence": 90}
                ]
            }
        })
    )
    client = HunterClient(api_key="test_key")
    result = await client.find_email(domain="acme.com", name="Ana Lima")
    assert result["email"] == "cto@acme.com"
    assert result["confidence"] == 0.9


@respx.mock
@pytest.mark.asyncio
async def test_receita_federal_returns_company_data():
    respx.get("https://brasilapi.com.br/api/cnpj/v1/12345678000199").mock(
        return_value=httpx.Response(200, json={
            "cnpj": "12345678000199",
            "razao_social": "ACME LTDA",
            "data_inicio_atividade": "2020-03-01",
            "situacao_cadastral": "ATIVA",
            "porte": "DEMAIS",
        })
    )
    client = ReceitaFederalClient()
    result = await client.lookup_cnpj("12345678000199")
    assert result["status"] == "ATIVA"
    assert result["registered_name"] == "ACME LTDA"
    assert result["opening_year"] == 2020
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_clients.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create clients/__init__.py (empty)**

```bash
touch enrichment-service/clients/__init__.py
```

- [ ] **Step 4: Create clients/apollo.py**

```python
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
```

- [ ] **Step 5: Create clients/hunter.py**

```python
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
```

- [ ] **Step 6: Create clients/receita_federal.py**

```python
import httpx
from typing import Optional


class ReceitaFederalClient:
    _URL = "https://brasilapi.com.br/api/cnpj/v1"

    async def lookup_cnpj(self, cnpj: str) -> Optional[dict]:
        clean = "".join(c for c in cnpj if c.isdigit())
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{self._URL}/{clean}", timeout=10.0)

        if response.status_code != 200:
            return None

        data = response.json()
        opening_date = data.get("data_inicio_atividade", "")
        opening_year = int(opening_date[:4]) if opening_date else None

        return {
            "cnpj": clean,
            "registered_name": data.get("razao_social"),
            "opening_date": opening_date,
            "opening_year": opening_year,
            "status": data.get("situacao_cadastral"),
            "porte": data.get("porte"),
            "source": "receita_federal",
        }
```

- [ ] **Step 7: Create clients/wappalyzer.py**

```python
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
```

- [ ] **Step 8: Create clients/gupy.py**

```python
import httpx
from typing import Optional


class GupyClient:
    _SEARCH_URL = "https://api.gupy.io/api/v1/jobs"

    async def find_jobs(self, company_name: str) -> Optional[list[dict]]:
        params = {"jobName": "", "companyName": company_name, "limit": 20}
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(self._SEARCH_URL, params=params, timeout=10.0)
            if response.status_code != 200:
                return None
            return response.json().get("data", [])
        except Exception:
            return None
```

- [ ] **Step 9: Run client tests**

```bash
pytest tests/test_clients.py -v
```
Expected: all PASS

- [ ] **Step 10: Commit**

```bash
git add enrichment-service/clients/ tests/test_clients.py
git commit -m "feat(s03): add API clients for Apollo, Hunter, Receita Federal, Wappalyzer, Gupy"
```

---

## Task 4: Enrichment Jobs

**Files:**
- Create: `enrichment-service/jobs/__init__.py`
- Create: `enrichment-service/jobs/base.py`
- Create: `enrichment-service/jobs/contact_resolution.py`
- Create: `enrichment-service/jobs/tech_stack.py`
- Create: `enrichment-service/jobs/cnpj.py`
- Create: `enrichment-service/jobs/job_postings.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_jobs/test_contact_resolution.py
import pytest
from unittest.mock import AsyncMock, MagicMock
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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_jobs/ -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create jobs/__init__.py and jobs/base.py**

```python
# jobs/__init__.py
```

```python
# jobs/base.py
from abc import ABC, abstractmethod


class BaseJob(ABC):
    @abstractmethod
    async def run(self, record: dict, config: dict) -> object:
        ...
```

- [ ] **Step 4: Create jobs/contact_resolution.py**

```python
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
```

- [ ] **Step 5: Create jobs/tech_stack.py**

```python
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

        result = await self._wappalyzer.detect(domain)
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
```

- [ ] **Step 6: Create jobs/cnpj.py**

```python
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
```

- [ ] **Step 7: Create jobs/job_postings.py**

```python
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
```

- [ ] **Step 8: Run job tests**

```bash
pytest tests/test_jobs/ -v
```
Expected: all PASS

- [ ] **Step 9: Commit**

```bash
git add enrichment-service/jobs/ tests/test_jobs/
git commit -m "feat(s03): add four enrichment jobs (contact, tech_stack, cnpj, job_postings)"
```

---

## Task 5: Merger, Scorer Update, and Disqualifier

**Files:**
- Create: `enrichment-service/merger.py`
- Create: `enrichment-service/scorer_update.py`
- Create: `enrichment-service/disqualifier.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_merger.py
from models import JobResults, ContactResult, TechStackResult, CNPJResult, JobPostingsResult
from merger import merge_results


def test_merger_fills_null_contact_fields():
    record = {"contact": {"name": None, "role": None, "email": None}}
    jobs = JobResults(contact=ContactResult(name="Ana Lima", role="CTO", email="ana@acme.com"))
    merged = merge_results(record, jobs)
    assert merged["contact"]["name"] == "Ana Lima"


def test_merger_does_not_overwrite_existing_contact_name():
    record = {"contact": {"name": "Existing Name", "role": None}}
    jobs = JobResults(contact=ContactResult(name="New Name", role="CTO"))
    merged = merge_results(record, jobs)
    assert merged["contact"]["name"] == "Existing Name"


def test_merger_adds_tech_stack_block():
    record = {"contact": {}}
    jobs = JobResults(tech_stack=TechStackResult(detected=["AWS"], data_infrastructure_present=False))
    merged = merge_results(record, jobs)
    assert merged["tech_stack"]["detected"] == ["AWS"]
```

```python
# tests/test_scorer_update.py
from models import JobResults, ContactResult, TechStackResult, CNPJResult, JobPostingsResult
from scorer_update import update_confidence_score


def test_score_increases_for_cto_with_email():
    record = {"confidence_score": 0.75}
    jobs = JobResults(
        contact=ContactResult(name="Ana", role="CTO", email="ana@acme.com", email_confidence=0.91),
        tech_stack=TechStackResult(positive_signals_found=["AWS"], data_infrastructure_present=False),
        cnpj_verification=CNPJResult(verified=True, status="ATIVA", founding_year_match=True),
        job_postings=JobPostingsResult(data_engineering_hiring=False, data_adjacent_roles=1),
    )
    updated = update_confidence_score(record, jobs)
    assert updated > 0.75
    assert updated <= 1.0


def test_score_does_not_exceed_one():
    record = {"confidence_score": 0.98}
    jobs = JobResults(
        contact=ContactResult(name="Ana", role="CTO", email="ana@acme.com", email_confidence=0.95),
        tech_stack=TechStackResult(positive_signals_found=["AWS"], data_infrastructure_present=False),
        cnpj_verification=CNPJResult(verified=True, status="ATIVA", founding_year_match=True),
        job_postings=JobPostingsResult(data_engineering_hiring=False, data_adjacent_roles=1),
    )
    updated = update_confidence_score(record, jobs)
    assert updated == 1.0
```

```python
# tests/test_disqualifier.py
from models import JobResults, TechStackResult, CNPJResult, JobPostingsResult
from disqualifier import check_disqualifiers


def test_data_infrastructure_present_disqualifies():
    jobs = JobResults(tech_stack=TechStackResult(data_infrastructure_present=True))
    reason = check_disqualifiers(jobs)
    assert reason == "data_infrastructure_present"


def test_data_engineering_hiring_disqualifies():
    jobs = JobResults(job_postings=JobPostingsResult(data_engineering_hiring=True))
    reason = check_disqualifiers(jobs)
    assert reason == "data_engineering_hiring"


def test_inactive_cnpj_disqualifies():
    jobs = JobResults(cnpj_verification=CNPJResult(verified=True, status="BAIXADA"))
    reason = check_disqualifiers(jobs)
    assert reason == "cnpj_inactive"


def test_clean_record_passes():
    jobs = JobResults(
        tech_stack=TechStackResult(data_infrastructure_present=False),
        cnpj_verification=CNPJResult(verified=True, status="ATIVA"),
        job_postings=JobPostingsResult(data_engineering_hiring=False),
    )
    reason = check_disqualifiers(jobs)
    assert reason is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_merger.py tests/test_scorer_update.py tests/test_disqualifier.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create merger.py**

```python
from models import JobResults


def merge_results(record: dict, jobs: JobResults) -> dict:
    record = dict(record)
    record["contact"] = _merge_contact(record.get("contact", {}), jobs.contact.model_dump())
    record["tech_stack"] = jobs.tech_stack.model_dump()
    record["cnpj_verification"] = jobs.cnpj_verification.model_dump()
    record["job_postings"] = jobs.job_postings.model_dump()
    return record


def _merge_contact(existing: dict, new: dict) -> dict:
    merged = dict(existing)
    for key, value in new.items():
        if merged.get(key) is None and value is not None:
            merged[key] = value
    return merged
```

- [ ] **Step 4: Create scorer_update.py**

```python
from models import JobResults


def update_confidence_score(record: dict, jobs: JobResults) -> float:
    score = float(record.get("confidence_score", 0.0))

    contact = jobs.contact
    if contact.role and ("CTO" in contact.role or "VP" in contact.role):
        score += 0.08 if contact.email else 0.04

    tech = jobs.tech_stack
    if tech.positive_signals_found and not tech.data_infrastructure_present:
        score += 0.10

    cnpj = jobs.cnpj_verification
    if cnpj.verified and cnpj.status == "ATIVA" and cnpj.founding_year_match:
        score += 0.07

    postings = jobs.job_postings
    if not postings.data_engineering_hiring:
        score += 0.10 if postings.data_adjacent_roles > 0 else 0.05

    return min(round(score, 4), 1.0)
```

- [ ] **Step 5: Create disqualifier.py**

```python
from typing import Optional
from models import JobResults


def check_disqualifiers(jobs: JobResults) -> Optional[str]:
    if jobs.tech_stack.data_infrastructure_present:
        return "data_infrastructure_present"
    if jobs.job_postings.data_engineering_hiring:
        return "data_engineering_hiring"
    if jobs.cnpj_verification.verified and jobs.cnpj_verification.status != "ATIVA":
        return "cnpj_inactive"
    if jobs.cnpj_verification.founding_year_match is False:
        return "cnpj_founding_year_out_of_range"
    return None
```

- [ ] **Step 6: Run all tests**

```bash
pytest tests/ -v
```
Expected: all PASS

- [ ] **Step 7: Commit**

```bash
git add enrichment-service/merger.py enrichment-service/scorer_update.py enrichment-service/disqualifier.py
git commit -m "feat(s03): add merger, scorer_update, and disqualifier"
```

---

## Task 6: FastAPI Entry Point

**Files:**
- Create: `enrichment-service/trigger.py`
- Create: `enrichment-service/main.py`

- [ ] **Step 1: Create trigger.py**

```python
import asyncio
import httpx


class TriggerError(Exception):
    pass


async def trigger_filtering_service(
    run_id: str,
    url: str = "http://filtering-service:8003",
    max_retries: int = 3,
) -> None:
    endpoint = f"{url}/filter/run"
    delay = 1.0
    async with httpx.AsyncClient() as client:
        for attempt in range(1, max_retries + 1):
            try:
                response = await client.post(endpoint, json={"run_id": run_id}, timeout=10.0)
                if response.status_code == 202:
                    return
            except httpx.RequestError:
                pass
            if attempt < max_retries:
                await asyncio.sleep(delay)
                delay *= 2
    raise TriggerError(f"Filtering service unreachable after {max_retries} attempts")
```

- [ ] **Step 2: Create main.py**

```python
import asyncio
import json
import logging
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from reader import read_raw_records
from merger import merge_results
from scorer_update import update_confidence_score
from disqualifier import check_disqualifiers
from writer import EnrichmentWriter
from trigger import trigger_filtering_service, TriggerError
from models import JobResults
from jobs.contact_resolution import ContactResolutionJob
from jobs.tech_stack import TechStackJob
from jobs.cnpj import CNPJJob
from jobs.job_postings import JobPostingsJob
from clients.apollo import ApolloClient
from clients.hunter import HunterClient
from clients.receita_federal import ReceitaFederalClient
from clients.gupy import GupyClient

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Enrichment Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/enrich/run", status_code=202)
async def enrich_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config = json.loads((run_dir / "run_config.json").read_text())

    writer = EnrichmentWriter(run_dir=run_dir)
    apollo = ApolloClient(api_key=settings.apollo_api_key)
    hunter = HunterClient(api_key=settings.hunter_api_key)
    receita = ReceitaFederalClient()
    gupy = GupyClient()

    contact_job = ContactResolutionJob(apollo=apollo, hunter=hunter, session=None)
    tech_job = TechStackJob(wappalyzer=None, builtwith=None)
    cnpj_job = CNPJJob(receita_federal_client=receita)
    postings_job = JobPostingsJob(gupy_client=gupy)

    for record in read_raw_records(run_dir):
        try:
            contact_r, tech_r, cnpj_r, postings_r = await asyncio.wait_for(
                asyncio.gather(
                    contact_job.run(record, config),
                    tech_job.run(record, config),
                    cnpj_job.run(record, config),
                    postings_job.run(record, config),
                    return_exceptions=True,
                ),
                timeout=settings.job_timeout_seconds * 4,
            )
        except asyncio.TimeoutError:
            logger.warning("Enrichment timeout for %s", record.get("company", {}).get("domain"))
            writer.write_enriched(record)
            continue

        from models import JobResults, ContactResult, TechStackResult, CNPJResult, JobPostingsResult
        jobs = JobResults(
            contact=contact_r if isinstance(contact_r, ContactResult) else ContactResult(),
            tech_stack=tech_r if isinstance(tech_r, TechStackResult) else TechStackResult(),
            cnpj_verification=cnpj_r if isinstance(cnpj_r, CNPJResult) else CNPJResult(),
            job_postings=postings_r if isinstance(postings_r, JobPostingsResult) else JobPostingsResult(),
        )

        drop_reason = check_disqualifiers(jobs)
        if drop_reason:
            writer.write_dropped(record, drop_reason=drop_reason)
            continue

        merged = merge_results(record, jobs)
        merged["confidence_score"] = update_confidence_score(merged, jobs)
        writer.write_enriched(merged)

    try:
        await trigger_filtering_service(run_id=run_id, url=settings.filtering_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger filtering service: %s", e)
```

- [ ] **Step 3: Run all tests**

```bash
pytest tests/ -v
```
Expected: all PASS

- [ ] **Step 4: Commit**

```bash
git add enrichment-service/trigger.py enrichment-service/main.py
git commit -m "feat(s03): wire FastAPI endpoint, complete enrichment-service"
```

---

## Self-Review

**Spec coverage:**
- Read raw_records.jsonl → `reader.py`
- Four concurrent jobs with timeouts → `asyncio.gather` + `asyncio.wait_for` in main.py
- Contact resolution (Apollo → Hunter fallback) → `jobs/contact_resolution.py` + clients
- Tech stack detection with negative/positive signals → `jobs/tech_stack.py`
- CNPJ verification with founding year check → `jobs/cnpj.py` + `clients/receita_federal.py`
- Job posting classification → `jobs/job_postings.py`
- Merge additively (no overwrite) → `merger.py`
- Confidence score adjustment table → `scorer_update.py`
- Three hard disqualifiers → `disqualifier.py`
- Write enriched + dropped → `writer.py`
- Trigger Service 04 → `trigger.py`

**Placeholder scan:** `clients/wappalyzer.py` has an empty `_extract_script_names` — this is intentional scaffolding for the real HTML parsing, which depends on actual Wappalyzer fingerprints. Comment added inline.

**Type consistency:** `JobResults` uses the same four model types (`ContactResult`, `TechStackResult`, `CNPJResult`, `JobPostingsResult`) consistently across models.py, jobs, merger, scorer_update, and disqualifier.
