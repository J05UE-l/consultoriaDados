# S01 Configuration Service — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the FastAPI entry point of the pipeline that validates the input JSON, derives computed fields, writes `run_config.json` to disk, and triggers the scraping service.

**Architecture:** Single FastAPI service with two Pydantic validation layers (schema + business logic), a field deriver, a run folder initializer, and an async HTTP trigger. Each responsibility lives in its own module. No database, no queue — files on disk only.

**Tech Stack:** Python 3.12, FastAPI, Pydantic v2, httpx (async HTTP), pytest + pytest-asyncio, uvicorn

---

## File Structure

```
config-service/
├── Dockerfile
├── requirements.txt
├── config.py                 # Service settings from env vars (Settings model)
├── main.py                   # FastAPI app, single POST /config/run endpoint
├── models/
│   ├── __init__.py
│   ├── config.py             # Pydantic models for the full input schema
│   └── validators.py         # Business logic validation (cross-field rules)
├── deriver.py                # Computes founded_year bounds from operation_years
├── initializer.py            # Creates run folder, writes run_config.json
└── trigger.py                # Async HTTP POST to scraping service with retry
tests/
├── conftest.py               # Shared fixtures
├── test_models.py            # Schema validation tests
├── test_validators.py        # Business logic validation tests
├── test_deriver.py           # Field derivation tests
├── test_initializer.py       # Folder creation and file write tests
├── test_trigger.py           # HTTP trigger tests (httpx mock)
└── test_main.py              # End-to-end endpoint tests
```

---

## Task 1: Project Scaffolding

**Files:**
- Create: `config-service/requirements.txt`
- Create: `config-service/Dockerfile`
- Create: `config-service/config.py`

- [ ] **Step 1: Create requirements.txt**

```
fastapi==0.111.0
uvicorn[standard]==0.29.0
pydantic==2.7.1
pydantic-settings==2.2.1
httpx==0.27.0
pytest==8.2.0
pytest-asyncio==0.23.6
httpx==0.27.0
```

- [ ] **Step 2: Create Dockerfile**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 3: Write failing test for Settings**

```python
# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.scraping_service_url == "http://scraping-service:8001"
    assert s.output_base_path == "./outputs"
    assert s.trigger_retry_count == 3
    assert s.log_level == "INFO"
```

- [ ] **Step 4: Run test to verify it fails**

```bash
cd config-service
pytest tests/test_config.py -v
```
Expected: `ModuleNotFoundError: No module named 'config'`

- [ ] **Step 5: Create config.py**

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    scraping_service_url: str = "http://scraping-service:8001"
    output_base_path: str = "./outputs"
    trigger_retry_count: int = 3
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
git add config-service/
git commit -m "feat(s01): scaffold config-service with requirements and settings"
```

---

## Task 2: Pydantic Input Models

**Files:**
- Create: `config-service/models/__init__.py`
- Create: `config-service/models/config.py`
- Create: `tests/test_models.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_models.py
import pytest
from pydantic import ValidationError
from models.config import RunConfig

VALID_PAYLOAD = {
    "run_id": "run_001",
    "meta": {
        "label": "Test run",
        "created_at": "2026-05-12T00:00:00Z",
        "owner": "test"
    },
    "icp": {
        "company_size": {"headcount_min": 40, "headcount_max": 100},
        "operation_years": {"min": 3, "max": 6},
        "geography": {"country": "Brazil", "regions": [], "cities": [], "exclude_regions": []},
        "niches": ["fintech", "healthtech"],
        "exclude_niches": ["crypto"],
        "languages": ["pt-BR"]
    },
    "llm_context": {
        "objective": "Find companies.",
        "persona": "You are a researcher.",
        "positive_signals": ["sig1", "sig2", "sig3"],
        "negative_signals": ["neg1", "neg2", "neg3"],
        "scoring_weights": {
            "niche_fit": 0.35,
            "absence_of_data_infrastructure": 0.30,
            "size_fit": 0.20,
            "seniority_of_contact": 0.15
        }
    },
    "scraping": {
        "sources": ["linkedin", "crunchbase"],
        "max_results_per_source": 50,
        "contact_roles": ["CTO", "VP of Engineering"],
        "required_fields": ["company_name", "domain"],
        "optional_fields": ["contact_email"]
    },
    "guardrails": {
        "min_confidence_score": 0.7,
        "require_verifiable_founding_date": True,
        "founding_date_accepted_sources": ["crunchbase"],
        "require_linkedin_presence": True,
        "reject_if_missing": ["company_name", "domain"],
        "flag_if_missing": ["contact_name"],
        "hard_filters": {"headcount_min": 40, "headcount_max": 100, "country": "Brazil"}
    }
}

def test_valid_payload_parses():
    config = RunConfig(**VALID_PAYLOAD)
    assert config.run_id == "run_001"
    assert config.icp.company_size.headcount_min == 40

def test_missing_run_id_raises():
    payload = {**VALID_PAYLOAD}
    del payload["run_id"]
    with pytest.raises(ValidationError) as exc:
        RunConfig(**payload)
    assert "run_id" in str(exc.value)

def test_confidence_score_out_of_range_raises():
    payload = {**VALID_PAYLOAD, "guardrails": {**VALID_PAYLOAD["guardrails"], "min_confidence_score": 1.5}}
    with pytest.raises(ValidationError):
        RunConfig(**payload)

def test_scoring_weights_values_are_floats():
    config = RunConfig(**VALID_PAYLOAD)
    assert isinstance(config.llm_context.scoring_weights.niche_fit, float)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_models.py -v
```
Expected: `ModuleNotFoundError: No module named 'models'`

- [ ] **Step 3: Create models/__init__.py (empty)**

```bash
touch config-service/models/__init__.py
```

- [ ] **Step 4: Create models/config.py**

```python
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class CompanySize(BaseModel):
    headcount_min: int = Field(ge=1)
    headcount_max: int = Field(ge=1)


class OperationYears(BaseModel):
    min: int = Field(ge=0)
    max: int = Field(ge=1)


class Geography(BaseModel):
    country: str
    regions: list[str] = []
    cities: list[str] = []
    exclude_regions: list[str] = []


class ICP(BaseModel):
    company_size: CompanySize
    operation_years: OperationYears
    geography: Geography
    niches: list[str] = Field(min_length=1)
    exclude_niches: list[str] = []
    languages: list[str] = []


class ScoringWeights(BaseModel):
    niche_fit: float = Field(ge=0.0, le=1.0)
    absence_of_data_infrastructure: float = Field(ge=0.0, le=1.0)
    size_fit: float = Field(ge=0.0, le=1.0)
    seniority_of_contact: float = Field(ge=0.0, le=1.0)


class LLMContext(BaseModel):
    objective: str
    persona: str
    positive_signals: list[str] = Field(min_length=1)
    negative_signals: list[str] = Field(min_length=1)
    scoring_weights: ScoringWeights


class Scraping(BaseModel):
    sources: list[str] = Field(min_length=1)
    max_results_per_source: int = Field(default=50, ge=1)
    contact_roles: list[str] = Field(min_length=1)
    required_fields: list[str] = Field(min_length=1)
    optional_fields: list[str] = []


class HardFilters(BaseModel):
    headcount_min: int
    headcount_max: int
    country: str
    founded_year_min: Optional[int] = None
    founded_year_max: Optional[int] = None


class Guardrails(BaseModel):
    min_confidence_score: float = Field(ge=0.0, le=1.0)
    require_verifiable_founding_date: bool
    founding_date_accepted_sources: list[str] = Field(min_length=1)
    require_linkedin_presence: bool
    reject_if_missing: list[str] = Field(min_length=1)
    flag_if_missing: list[str] = []
    hard_filters: HardFilters


class Meta(BaseModel):
    label: Optional[str] = None
    created_at: datetime
    owner: Optional[str] = None


class RunConfig(BaseModel):
    run_id: str
    meta: Meta
    icp: ICP
    llm_context: LLMContext
    scraping: Scraping
    guardrails: Guardrails
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
pytest tests/test_models.py -v
```
Expected: 4 PASS

- [ ] **Step 6: Commit**

```bash
git add config-service/models/
git add tests/test_models.py
git commit -m "feat(s01): add Pydantic input models for RunConfig"
```

---

## Task 3: Business Logic Validators

**Files:**
- Create: `config-service/models/validators.py`
- Create: `tests/test_validators.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_validators.py
import pytest
from models.config import RunConfig
from models.validators import validate_business_rules, ValidationError as BizError

from tests.test_models import VALID_PAYLOAD
import copy


def test_scoring_weights_sum_to_one():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["llm_context"]["scoring_weights"]["niche_fit"] = 0.99
    config = RunConfig(**payload)
    with pytest.raises(BizError, match="scoring_weights must sum to 1.0"):
        validate_business_rules(config)


def test_operation_years_min_lt_max():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["icp"]["operation_years"]["min"] = 6
    payload["icp"]["operation_years"]["max"] = 3
    config = RunConfig(**payload)
    with pytest.raises(BizError, match="operation_years.min must be less than max"):
        validate_business_rules(config)


def test_headcount_min_lt_max():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["icp"]["company_size"]["headcount_min"] = 100
    payload["icp"]["company_size"]["headcount_max"] = 40
    config = RunConfig(**payload)
    with pytest.raises(BizError, match="headcount_min must be less than headcount_max"):
        validate_business_rules(config)


def test_reject_if_missing_subset_of_required_fields():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["guardrails"]["reject_if_missing"] = ["company_name", "domain", "mystery_field"]
    config = RunConfig(**payload)
    with pytest.raises(BizError, match="reject_if_missing"):
        validate_business_rules(config)


def test_positive_signals_min_three():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["llm_context"]["positive_signals"] = ["sig1", "sig2"]
    with pytest.raises(Exception):
        RunConfig(**payload)


def test_valid_config_passes_all_rules():
    config = RunConfig(**VALID_PAYLOAD)
    validate_business_rules(config)  # should not raise
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_validators.py -v
```
Expected: `ImportError: cannot import name 'validate_business_rules'`

- [ ] **Step 3: Create models/validators.py**

```python
from models.config import RunConfig


class ValidationError(Exception):
    pass


def validate_business_rules(config: RunConfig) -> None:
    _check_scoring_weights(config)
    _check_operation_years(config)
    _check_headcount(config)
    _check_reject_subset(config)


def _check_scoring_weights(config: RunConfig) -> None:
    weights = config.llm_context.scoring_weights
    total = round(
        weights.niche_fit
        + weights.absence_of_data_infrastructure
        + weights.size_fit
        + weights.seniority_of_contact,
        10,
    )
    if abs(total - 1.0) > 1e-9:
        raise ValidationError(f"scoring_weights must sum to 1.0, got {total}")


def _check_operation_years(config: RunConfig) -> None:
    years = config.icp.operation_years
    if years.min >= years.max:
        raise ValidationError(
            f"operation_years.min must be less than max, got min={years.min} max={years.max}"
        )


def _check_headcount(config: RunConfig) -> None:
    size = config.icp.company_size
    if size.headcount_min >= size.headcount_max:
        raise ValidationError(
            f"headcount_min must be less than headcount_max, got {size.headcount_min} >= {size.headcount_max}"
        )


def _check_reject_subset(config: RunConfig) -> None:
    required = set(config.scraping.required_fields)
    reject = set(config.guardrails.reject_if_missing)
    diff = reject - required
    if diff:
        raise ValidationError(
            f"reject_if_missing contains fields not in required_fields: {diff}"
        )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_validators.py -v
```
Expected: 6 PASS

- [ ] **Step 5: Commit**

```bash
git add config-service/models/validators.py tests/test_validators.py
git commit -m "feat(s01): add business logic validators for RunConfig"
```

---

## Task 4: Field Deriver

**Files:**
- Create: `config-service/deriver.py`
- Create: `tests/test_deriver.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_deriver.py
from datetime import date
from models.config import RunConfig
from deriver import derive_fields
from tests.test_models import VALID_PAYLOAD
import copy


def test_derives_founded_year_min_from_operation_years_max():
    config = RunConfig(**VALID_PAYLOAD)
    current_year = date.today().year
    result = derive_fields(config)
    expected_min = current_year - config.icp.operation_years.max
    assert result.guardrails.hard_filters.founded_year_min == expected_min


def test_derives_founded_year_max_from_operation_years_min():
    config = RunConfig(**VALID_PAYLOAD)
    current_year = date.today().year
    result = derive_fields(config)
    expected_max = current_year - config.icp.operation_years.min
    assert result.guardrails.hard_filters.founded_year_max == expected_max


def test_explicit_founded_year_min_not_overridden():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["guardrails"]["hard_filters"]["founded_year_min"] = 2010
    config = RunConfig(**payload)
    result = derive_fields(config)
    assert result.guardrails.hard_filters.founded_year_min == 2010


def test_explicit_founded_year_max_not_overridden():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["guardrails"]["hard_filters"]["founded_year_max"] = 2023
    config = RunConfig(**payload)
    result = derive_fields(config)
    assert result.guardrails.hard_filters.founded_year_max == 2023
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_deriver.py -v
```
Expected: `ModuleNotFoundError: No module named 'deriver'`

- [ ] **Step 3: Create deriver.py**

```python
from datetime import date
from models.config import RunConfig


def derive_fields(config: RunConfig) -> RunConfig:
    current_year = date.today().year
    hard_filters = config.guardrails.hard_filters

    if hard_filters.founded_year_min is None:
        hard_filters.founded_year_min = current_year - config.icp.operation_years.max

    if hard_filters.founded_year_max is None:
        hard_filters.founded_year_max = current_year - config.icp.operation_years.min

    return config
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_deriver.py -v
```
Expected: 4 PASS

- [ ] **Step 5: Commit**

```bash
git add config-service/deriver.py tests/test_deriver.py
git commit -m "feat(s01): add field deriver for founded_year bounds"
```

---

## Task 5: Run Folder Initializer

**Files:**
- Create: `config-service/initializer.py`
- Create: `tests/test_initializer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_initializer.py
import json
import pytest
from pathlib import Path
from models.config import RunConfig
from initializer import initialize_run, RunAlreadyExistsError
from tests.test_models import VALID_PAYLOAD


def test_creates_run_folder(tmp_path):
    config = RunConfig(**VALID_PAYLOAD)
    initialize_run(config, base_path=str(tmp_path))
    run_dir = tmp_path / "run_001"
    assert run_dir.is_dir()


def test_writes_run_config_json(tmp_path):
    config = RunConfig(**VALID_PAYLOAD)
    initialize_run(config, base_path=str(tmp_path))
    config_file = tmp_path / "run_001" / "run_config.json"
    assert config_file.exists()
    data = json.loads(config_file.read_text())
    assert data["run_id"] == "run_001"


def test_raises_if_run_already_exists(tmp_path):
    config = RunConfig(**VALID_PAYLOAD)
    initialize_run(config, base_path=str(tmp_path))
    with pytest.raises(RunAlreadyExistsError):
        initialize_run(config, base_path=str(tmp_path))


def test_written_config_includes_derived_fields(tmp_path):
    config = RunConfig(**VALID_PAYLOAD)
    initialize_run(config, base_path=str(tmp_path))
    data = json.loads((tmp_path / "run_001" / "run_config.json").read_text())
    assert data["guardrails"]["hard_filters"]["founded_year_min"] is not None
    assert data["guardrails"]["hard_filters"]["founded_year_max"] is not None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_initializer.py -v
```
Expected: `ModuleNotFoundError: No module named 'initializer'`

- [ ] **Step 3: Create initializer.py**

```python
import json
from pathlib import Path
from models.config import RunConfig
from deriver import derive_fields


class RunAlreadyExistsError(Exception):
    pass


def initialize_run(config: RunConfig, base_path: str = "./outputs") -> Path:
    config = derive_fields(config)
    run_dir = Path(base_path) / config.run_id

    if run_dir.exists():
        raise RunAlreadyExistsError(f"Run folder already exists: {run_dir}")

    run_dir.mkdir(parents=True)
    config_path = run_dir / "run_config.json"
    config_path.write_text(
        json.dumps(config.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return run_dir
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_initializer.py -v
```
Expected: 4 PASS

- [ ] **Step 5: Commit**

```bash
git add config-service/initializer.py tests/test_initializer.py
git commit -m "feat(s01): add run folder initializer with conflict detection"
```

---

## Task 6: Pipeline Trigger

**Files:**
- Create: `config-service/trigger.py`
- Create: `tests/test_trigger.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_trigger.py
import pytest
import httpx
import respx
from trigger import trigger_scraping_service, TriggerError


@respx.mock
@pytest.mark.asyncio
async def test_trigger_sends_post_with_run_id():
    route = respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(202)
    )
    await trigger_scraping_service("run_001", url="http://scraping-service:8001")
    assert route.called
    assert route.calls[0].request.url.path == "/scrape/run"


@respx.mock
@pytest.mark.asyncio
async def test_trigger_retries_on_failure_then_succeeds():
    route = respx.post("http://scraping-service:8001/scrape/run").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(503),
            httpx.Response(202),
        ]
    )
    await trigger_scraping_service("run_001", url="http://scraping-service:8001", max_retries=3)
    assert route.call_count == 3


@respx.mock
@pytest.mark.asyncio
async def test_trigger_raises_after_all_retries_fail():
    respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(503)
    )
    with pytest.raises(TriggerError):
        await trigger_scraping_service(
            "run_001", url="http://scraping-service:8001", max_retries=2
        )
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pip install respx
pytest tests/test_trigger.py -v
```
Expected: `ModuleNotFoundError: No module named 'trigger'`

- [ ] **Step 3: Create trigger.py**

```python
import asyncio
import httpx


class TriggerError(Exception):
    pass


async def trigger_scraping_service(
    run_id: str,
    url: str = "http://scraping-service:8001",
    max_retries: int = 3,
) -> None:
    endpoint = f"{url}/scrape/run"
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

    raise TriggerError(
        f"Scraping service unreachable after {max_retries} attempts: {endpoint}"
    )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_trigger.py -v
```
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
git add config-service/trigger.py tests/test_trigger.py
git commit -m "feat(s01): add async HTTP trigger with exponential backoff retry"
```

---

## Task 7: FastAPI Entry Point

**Files:**
- Create: `config-service/main.py`
- Create: `tests/test_main.py`
- Create: `tests/conftest.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/conftest.py
import pytest
from httpx import AsyncClient, ASGITransport
from main import app

@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
```

```python
# tests/test_main.py
import json
import pytest
import respx
import httpx
from pathlib import Path
from tests.test_models import VALID_PAYLOAD


@respx.mock
@pytest.mark.asyncio
async def test_post_config_run_returns_202(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(202)
    )
    response = await client.post("/config/run", json=VALID_PAYLOAD)
    assert response.status_code == 202
    assert response.json()["run_id"] == "run_001"


@pytest.mark.asyncio
async def test_post_config_run_returns_422_on_schema_error(client):
    bad_payload = {**VALID_PAYLOAD, "run_id": None}
    response = await client.post("/config/run", json=bad_payload)
    assert response.status_code == 422


@respx.mock
@pytest.mark.asyncio
async def test_post_config_run_returns_409_on_duplicate_run_id(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(202)
    )
    await client.post("/config/run", json=VALID_PAYLOAD)
    response = await client.post("/config/run", json=VALID_PAYLOAD)
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_post_config_run_returns_422_on_business_rule_violation(client):
    payload = {**VALID_PAYLOAD}
    payload["llm_context"] = {
        **payload["llm_context"],
        "scoring_weights": {
            "niche_fit": 0.99,
            "absence_of_data_infrastructure": 0.30,
            "size_fit": 0.20,
            "seniority_of_contact": 0.15,
        }
    }
    response = await client.post("/config/run", json=payload)
    assert response.status_code == 422
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_main.py -v
```
Expected: `ModuleNotFoundError: No module named 'main'`

- [ ] **Step 3: Create main.py**

```python
import logging
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import ValidationError as PydanticValidationError

from config import settings
from models.config import RunConfig
from models.validators import validate_business_rules, ValidationError as BizValidationError
from initializer import initialize_run, RunAlreadyExistsError
from trigger import trigger_scraping_service, TriggerError

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Config Service")


@app.post("/config/run", status_code=202)
async def config_run(payload: RunConfig):
    try:
        validate_business_rules(payload)
    except BizValidationError as e:
        return JSONResponse(status_code=422, content={"detail": str(e)})

    try:
        initialize_run(payload, base_path=settings.output_base_path)
    except RunAlreadyExistsError as e:
        return JSONResponse(status_code=409, content={"detail": str(e)})

    try:
        await trigger_scraping_service(
            run_id=payload.run_id,
            url=settings.scraping_service_url,
            max_retries=settings.trigger_retry_count,
        )
    except TriggerError as e:
        return JSONResponse(status_code=503, content={"detail": str(e)})

    logger.info("Run %s initialized and scraping service triggered", payload.run_id)
    return {"run_id": payload.run_id, "status": "accepted"}
```

- [ ] **Step 4: Run all tests**

```bash
pytest tests/ -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add config-service/main.py tests/test_main.py tests/conftest.py
git commit -m "feat(s01): wire FastAPI endpoint, complete config-service"
```

---

## Self-Review

**Spec coverage:**
- Accept and parse input JSON → Task 7 (FastAPI POST, Pydantic parsing)
- Layer 1 schema validation → Task 2 (models/config.py)
- Layer 2 business logic validation → Task 3 (validators.py)
- Field derivation (founded_year bounds) → Task 4 (deriver.py)
- Run folder creation + run_config.json write → Task 5 (initializer.py)
- 409 on duplicate run_id → Task 5 + Task 7
- HTTP trigger to Service 02 with retry → Task 6 (trigger.py)
- 503 if scraping service unreachable → Task 7
- Environment variable config → Task 1

**Placeholder scan:** None found. All steps contain actual code.

**Type consistency:** `RunConfig` defined in Task 2, used identically in Tasks 3, 4, 5, 6, 7. `RunAlreadyExistsError` defined in Task 5, imported in Task 7. `TriggerError` defined in Task 6, imported in Task 7.
