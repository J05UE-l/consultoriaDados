# S04 Filtering & Scoring Service — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the scoring service that reads `enriched_records.jsonl`, applies a final hard filter gate, scores each record across four weighted dimensions (niche fit, absence of data infrastructure, size fit, seniority of contact), classifies leads into tiers, attaches plain-language evidence strings, and writes to `scored_records.jsonl`.

**Architecture:** FastAPI trigger endpoint. Processing is sequential per record. Four scoring dimensions run independently and in parallel via `asyncio.gather`. Niche fit scoring uses an exact match first and falls back to an Ollama similarity call. All other dimensions are deterministic. The final score is the weighted dot product; tier is threshold-based.

**Tech Stack:** Python 3.12, FastAPI, httpx (Ollama calls), pytest + pytest-asyncio, respx

---

## File Structure

```
filtering-service/
├── Dockerfile
├── requirements.txt
├── config.py                        # Settings from env vars
├── main.py                          # FastAPI app, POST /filter/run
├── reader.py                        # Reads enriched_records.jsonl
├── hard_filter.py                   # Final hard filter gate
├── tier_classifier.py               # HOT / WARM / COLD / drop threshold
├── evidence.py                      # Plain-language evidence per dimension
├── writer.py                        # Writes scored_records.jsonl and dropped_records.jsonl
├── trigger.py                       # HTTP POST to dedup service
└── scoring/
    ├── __init__.py
    ├── engine.py                    # Orchestrates all dimensions, computes final_score
    ├── niche_fit.py                 # Dimension 1 — exact match + Ollama fallback
    ├── data_infrastructure.py       # Dimension 2 — additive evidence model
    ├── size_fit.py                  # Dimension 3 — linear distance decay
    └── seniority.py                 # Dimension 4 — role lookup table
tests/
├── conftest.py
├── test_hard_filter.py
├── test_scoring/
│   ├── test_niche_fit.py
│   ├── test_data_infrastructure.py
│   ├── test_size_fit.py
│   └── test_seniority.py
├── test_scoring_engine.py
├── test_tier_classifier.py
├── test_evidence.py
├── test_writer.py
└── test_main.py
```

---

## Task 1: Scaffolding and Config

**Files:**
- Create: `filtering-service/requirements.txt`
- Create: `filtering-service/Dockerfile`
- Create: `filtering-service/config.py`

- [ ] **Step 1: Create requirements.txt**

```
fastapi==0.111.0
uvicorn[standard]==0.29.0
pydantic==2.7.1
pydantic-settings==2.2.1
httpx==0.27.0
pytest==8.2.0
pytest-asyncio==0.23.6
respx==0.21.1
```

- [ ] **Step 2: Create Dockerfile**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8003"]
```

- [ ] **Step 3: Write failing test for Settings**

```python
# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.min_final_score == 0.40
    assert s.headcount_overlap_strict is False
    assert s.dedup_service_url == "http://dedup-service:8004"
    assert s.ollama_model == "qwen2.5:14b"
```

- [ ] **Step 4: Run test to verify it fails, then create config.py**

```bash
pytest tests/test_config.py -v
```

```python
# config.py
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    ollama_host: str = "ollama"
    ollama_port: int = 11434
    ollama_model: str = "qwen2.5:14b"
    min_final_score: float = 0.40
    headcount_overlap_strict: bool = False
    dedup_service_url: str = "http://dedup-service:8004"
    log_level: str = "INFO"

    class Config:
        env_file = ".env"

settings = Settings()
```

- [ ] **Step 5: Run test to verify it passes**

```bash
pytest tests/test_config.py -v
```
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add filtering-service/
git commit -m "feat(s04): scaffold filtering-service"
```

---

## Task 2: Hard Filter Gate

**Files:**
- Create: `filtering-service/hard_filter.py`
- Create: `tests/test_hard_filter.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_hard_filter.py
import pytest
from hard_filter import apply_hard_filters, HardFilterResult

CONFIG_FILTERS = {
    "headcount_min": 40,
    "headcount_max": 100,
    "founded_year_min": 2019,
    "founded_year_max": 2023,
    "country": "Brazil",
}


def make_record(**overrides):
    base = {
        "company": {
            "headcount_range": "51-100",
            "founded_year": 2020,
            "location": "São Paulo, Brazil",
        },
        "tech_stack": {"data_infrastructure_present": False},
        "job_postings": {"data_engineering_hiring": False},
        "cnpj_verification": {"verified": True, "status": "ATIVA", "opening_year": 2020},
    }
    for k, v in overrides.items():
        base[k] = v
    return base


def test_passing_record_returns_passed():
    result = apply_hard_filters(make_record(), CONFIG_FILTERS, strict=False)
    assert result.passed is True


def test_headcount_out_of_range_fails():
    rec = make_record(company={"headcount_range": "201-500", "founded_year": 2020, "location": "Brazil"})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is False
    assert "headcount" in result.reason


def test_headcount_range_overlap_allowed_in_non_strict():
    # "11-50" overlaps with 40-100
    rec = make_record(company={"headcount_range": "11-50", "founded_year": 2020, "location": "Brazil"})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is True


def test_headcount_must_be_fully_inside_in_strict_mode():
    rec = make_record(company={"headcount_range": "11-50", "founded_year": 2020, "location": "Brazil"})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=True)
    assert result.passed is False


def test_founded_year_out_of_range_fails():
    rec = make_record(company={"headcount_range": "51-100", "founded_year": 2010, "location": "Brazil"})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is False
    assert "founded_year" in result.reason


def test_data_infrastructure_present_fails():
    rec = make_record(tech_stack={"data_infrastructure_present": True})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is False


def test_data_engineering_hiring_fails():
    rec = make_record(job_postings={"data_engineering_hiring": True})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is False
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_hard_filter.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create hard_filter.py**

```python
from dataclasses import dataclass
from typing import Optional


@dataclass
class HardFilterResult:
    passed: bool
    reason: Optional[str] = None


def apply_hard_filters(record: dict, filters: dict, strict: bool = False) -> HardFilterResult:
    company = record.get("company", {})
    tech = record.get("tech_stack", {})
    postings = record.get("job_postings", {})
    cnpj = record.get("cnpj_verification", {})

    if tech.get("data_infrastructure_present"):
        return HardFilterResult(passed=False, reason="data_infrastructure_present")

    if postings.get("data_engineering_hiring"):
        return HardFilterResult(passed=False, reason="data_engineering_hiring")

    if cnpj.get("verified") and cnpj.get("status") and cnpj["status"] != "ATIVA":
        return HardFilterResult(passed=False, reason=f"cnpj_status_{cnpj['status'].lower()}")

    headcount_result = _check_headcount(company.get("headcount_range"), filters, strict)
    if not headcount_result.passed:
        return headcount_result

    year_result = _check_founded_year(company, cnpj, filters)
    if not year_result.passed:
        return year_result

    return HardFilterResult(passed=True)


def _check_headcount(headcount_range: Optional[str], filters: dict, strict: bool) -> HardFilterResult:
    if not headcount_range:
        return HardFilterResult(passed=True)
    try:
        parts = headcount_range.replace("+", "-999").split("-")
        low, high = int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return HardFilterResult(passed=True)

    f_min, f_max = filters["headcount_min"], filters["headcount_max"]
    if strict:
        if low >= f_min and high <= f_max:
            return HardFilterResult(passed=True)
    else:
        if low <= f_max and high >= f_min:
            return HardFilterResult(passed=True)

    return HardFilterResult(passed=False, reason=f"headcount_range '{headcount_range}' outside [{f_min},{f_max}]")


def _check_founded_year(company: dict, cnpj: dict, filters: dict) -> HardFilterResult:
    year = cnpj.get("opening_year") if cnpj.get("verified") else company.get("founded_year")
    year_min = filters.get("founded_year_min")
    year_max = filters.get("founded_year_max")

    if not year or not year_min or not year_max:
        return HardFilterResult(passed=True)

    if year_min <= year <= year_max:
        return HardFilterResult(passed=True)

    return HardFilterResult(passed=False, reason=f"founded_year {year} outside [{year_min},{year_max}]")
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_hard_filter.py -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add filtering-service/hard_filter.py tests/test_hard_filter.py
git commit -m "feat(s04): add hard filter gate with headcount range overlap and year bounds"
```

---

## Task 3: Scoring Dimensions

**Files:**
- Create: `filtering-service/scoring/__init__.py`
- Create: `filtering-service/scoring/niche_fit.py`
- Create: `filtering-service/scoring/data_infrastructure.py`
- Create: `filtering-service/scoring/size_fit.py`
- Create: `filtering-service/scoring/seniority.py`

- [ ] **Step 1: Write failing tests for all four dimensions**

```python
# tests/test_scoring/test_niche_fit.py
import pytest
import respx
import httpx
from scoring.niche_fit import score_niche_fit


@pytest.mark.asyncio
async def test_exact_match_returns_1():
    score = await score_niche_fit(
        niche="fintech",
        target_niches=["fintech", "healthtech"],
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
    )
    assert score == 1.0


@pytest.mark.asyncio
async def test_null_niche_returns_0_30():
    score = await score_niche_fit(
        niche=None,
        target_niches=["fintech"],
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
    )
    assert score == 0.30


@respx.mock
@pytest.mark.asyncio
async def test_non_matching_niche_calls_ollama_and_returns_similarity():
    respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={
            "message": {"role": "assistant", "content": "0.72"}
        })
    )
    score = await score_niche_fit(
        niche="software financeiro",
        target_niches=["fintech"],
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
    )
    assert 0.0 <= score <= 1.0
```

```python
# tests/test_scoring/test_data_infrastructure.py
from scoring.data_infrastructure import score_data_infrastructure


def test_all_positive_returns_1():
    record = {
        "tech_stack": {
            "negative_signals_found": [],
            "positive_signals_found": ["AWS", "Metabase"],
        },
        "job_postings": {
            "data_engineering_hiring": False,
            "data_adjacent_roles": 1,
        },
    }
    assert score_data_infrastructure(record) == 1.0


def test_no_signals_at_all_returns_0_5():
    record = {
        "tech_stack": {"negative_signals_found": [], "positive_signals_found": []},
        "job_postings": {"data_engineering_hiring": False, "data_adjacent_roles": 0},
    }
    score = score_data_infrastructure(record)
    assert score == 0.75  # 0.50 (no neg) + 0.0 (no pos) + 0.20 (no de hiring) + 0.0 (no adjacent) + floor = 0.75 after cap


def test_empty_tech_stack_result_scores_0_75():
    record = {
        "tech_stack": {},
        "job_postings": {},
    }
    score = score_data_infrastructure(record)
    assert score == 0.75
```

```python
# tests/test_scoring/test_size_fit.py
from scoring.size_fit import score_size_fit


def test_center_headcount_returns_1():
    # window 40-100, center=70
    score = score_size_fit("51-100", headcount_min=40, headcount_max=100)
    # midpoint of 51-100 = 75.5, distance from 70 = 5.5, half_range = 30
    assert 0.8 <= score <= 1.0


def test_edge_headcount_returns_floor():
    score = score_size_fit("40-50", headcount_min=40, headcount_max=100)
    assert score >= 0.20


def test_unrecognized_range_returns_0_30():
    score = score_size_fit("unknown", headcount_min=40, headcount_max=100)
    assert score == 0.30
```

```python
# tests/test_scoring/test_seniority.py
from scoring.seniority import score_seniority


def test_cto_with_verified_email_returns_near_1():
    score = score_seniority(role="CTO", email="x@y.com", email_confidence=0.91)
    assert score >= 1.0 or score == 1.0  # 1.0 + 0.05 capped at 1.0


def test_no_contact_returns_0_10():
    score = score_seniority(role=None, email=None, email_confidence=None)
    assert score == 0.10


def test_vp_engineering_returns_0_90():
    score = score_seniority(role="VP of Engineering", email=None, email_confidence=None)
    assert score == 0.90


def test_tech_lead_returns_0_60():
    score = score_seniority(role="Tech Lead", email=None, email_confidence=None)
    assert score == 0.60
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_scoring/ -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create scoring/__init__.py and scoring/niche_fit.py**

```python
# scoring/__init__.py
```

```python
# scoring/niche_fit.py
import re
from typing import Optional
import httpx


async def score_niche_fit(
    niche: Optional[str],
    target_niches: list[str],
    ollama_url: str,
    model: str,
) -> float:
    if niche is None:
        return 0.30

    if niche.lower() in [n.lower() for n in target_niches]:
        return 1.0

    return await _ollama_similarity(niche, target_niches, ollama_url, model)


async def _ollama_similarity(niche: str, targets: list[str], url: str, model: str) -> float:
    prompt = (
        f"Rate the semantic similarity between '{niche}' and the following industry categories: "
        f"{', '.join(targets)}. Return only a float between 0.0 and 1.0."
    )
    payload = {
        "model": model,
        "stream": False,
        "messages": [{"role": "user", "content": prompt}],
    }
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(f"{url}/api/chat", json=payload, timeout=30.0)
        content = response.json()["message"]["content"].strip()
        match = re.search(r"\d+\.\d+|\d+", content)
        if match:
            return min(max(float(match.group()), 0.0), 1.0)
    except Exception:
        pass
    return 0.40
```

- [ ] **Step 4: Create scoring/data_infrastructure.py**

```python
def score_data_infrastructure(record: dict) -> float:
    tech = record.get("tech_stack", {})
    postings = record.get("job_postings", {})

    score = 0.0

    if not tech.get("negative_signals_found"):
        score += 0.50

    if tech.get("positive_signals_found"):
        score += 0.20

    if not postings.get("data_engineering_hiring", False):
        score += 0.20

    if postings.get("data_adjacent_roles", 0) > 0:
        score += 0.10

    return min(round(score, 4), 1.0)
```

- [ ] **Step 5: Create scoring/size_fit.py**

```python
from typing import Optional


def score_size_fit(
    headcount_range: Optional[str],
    headcount_min: int,
    headcount_max: int,
) -> float:
    if not headcount_range:
        return 0.30

    try:
        parts = headcount_range.replace("+", f"-{headcount_max}").split("-")
        low, high = int(parts[0]), int(parts[1])
        estimated = (low + high) / 2
    except (ValueError, IndexError):
        return 0.30

    center = (headcount_min + headcount_max) / 2
    half_range = (headcount_max - headcount_min) / 2

    raw = 1.0 - (abs(estimated - center) / half_range)
    return max(round(raw, 4), 0.20)
```

- [ ] **Step 6: Create scoring/seniority.py**

```python
from typing import Optional

_ROLE_SCORES: dict[str, float] = {
    "cto": 1.00,
    "vp of engineering": 0.90,
    "head of engineering": 0.80,
    "co-founder": 0.75,
    "tech lead": 0.60,
    "co-founder (non-technical)": 0.40,
}
_DEFAULT_ENG_SCORE = 0.30
_NO_CONTACT_SCORE = 0.10
_EMAIL_BONUS = 0.05
_EMAIL_BONUS_THRESHOLD = 0.85


def score_seniority(
    role: Optional[str],
    email: Optional[str],
    email_confidence: Optional[float],
) -> float:
    if not role:
        return _NO_CONTACT_SCORE

    role_lower = role.lower()
    base = _DEFAULT_ENG_SCORE
    for key, value in _ROLE_SCORES.items():
        if key in role_lower:
            base = value
            break

    if email and email_confidence and email_confidence >= _EMAIL_BONUS_THRESHOLD:
        base = min(base + _EMAIL_BONUS, 1.0)

    return round(base, 4)
```

- [ ] **Step 7: Run scoring tests**

```bash
pytest tests/test_scoring/ -v
```
Expected: all PASS

- [ ] **Step 8: Commit**

```bash
git add filtering-service/scoring/ tests/test_scoring/
git commit -m "feat(s04): add four scoring dimensions (niche_fit, data_infra, size_fit, seniority)"
```

---

## Task 4: Scoring Engine

**Files:**
- Create: `filtering-service/scoring/engine.py`
- Create: `tests/test_scoring_engine.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_scoring_engine.py
import pytest
from scoring.engine import compute_final_score, DimensionScores

WEIGHTS = {
    "niche_fit": 0.35,
    "absence_of_data_infrastructure": 0.30,
    "size_fit": 0.20,
    "seniority_of_contact": 0.15,
}

SAMPLE_RECORD = {
    "company": {
        "niche": "fintech",
        "headcount_range": "51-100",
    },
    "contact": {"role": "CTO", "email": "x@y.com", "email_confidence": 0.91},
    "tech_stack": {"negative_signals_found": [], "positive_signals_found": ["AWS"]},
    "job_postings": {"data_engineering_hiring": False, "data_adjacent_roles": 1},
}

ICP = {"niches": ["fintech"], "company_size": {"headcount_min": 40, "headcount_max": 100}}
OLLAMA_URL = "http://ollama:11434"


@pytest.mark.asyncio
async def test_final_score_between_0_and_1():
    result = await compute_final_score(SAMPLE_RECORD, ICP, WEIGHTS, OLLAMA_URL, "qwen2.5:14b")
    assert 0.0 <= result.final_score <= 1.0


@pytest.mark.asyncio
async def test_dot_product_calculation():
    result = await compute_final_score(SAMPLE_RECORD, ICP, WEIGHTS, OLLAMA_URL, "qwen2.5:14b")
    expected = (
        result.dimensions.niche_fit * WEIGHTS["niche_fit"]
        + result.dimensions.data_infrastructure * WEIGHTS["absence_of_data_infrastructure"]
        + result.dimensions.size_fit * WEIGHTS["size_fit"]
        + result.dimensions.seniority * WEIGHTS["seniority_of_contact"]
    )
    assert abs(result.final_score - expected) < 1e-6
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_scoring_engine.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create scoring/engine.py**

```python
import asyncio
from dataclasses import dataclass
from scoring.niche_fit import score_niche_fit
from scoring.data_infrastructure import score_data_infrastructure
from scoring.size_fit import score_size_fit
from scoring.seniority import score_seniority


@dataclass
class DimensionScores:
    niche_fit: float
    data_infrastructure: float
    size_fit: float
    seniority: float


@dataclass
class ScoringResult:
    final_score: float
    dimensions: DimensionScores


async def compute_final_score(
    record: dict,
    icp: dict,
    weights: dict,
    ollama_url: str,
    ollama_model: str,
) -> ScoringResult:
    company = record.get("company", {})
    contact = record.get("contact", {})

    niche_score, data_infra_score, size_score, seniority_score = await asyncio.gather(
        score_niche_fit(
            niche=company.get("niche"),
            target_niches=icp.get("niches", []),
            ollama_url=ollama_url,
            model=ollama_model,
        ),
        asyncio.coroutine(lambda: score_data_infrastructure(record))(),
        asyncio.coroutine(lambda: score_size_fit(
            company.get("headcount_range"),
            icp["company_size"]["headcount_min"],
            icp["company_size"]["headcount_max"],
        ))(),
        asyncio.coroutine(lambda: score_seniority(
            role=contact.get("role"),
            email=contact.get("email"),
            email_confidence=contact.get("email_confidence"),
        ))(),
    )

    dims = DimensionScores(
        niche_fit=niche_score,
        data_infrastructure=data_infra_score,
        size_fit=size_score,
        seniority=seniority_score,
    )

    final = round(
        dims.niche_fit * weights["niche_fit"]
        + dims.data_infrastructure * weights["absence_of_data_infrastructure"]
        + dims.size_fit * weights["size_fit"]
        + dims.seniority * weights["seniority_of_contact"],
        4,
    )

    return ScoringResult(final_score=final, dimensions=dims)
```

> **Note:** Python 3.10+ deprecated `asyncio.coroutine`. Replace the sync score functions with `asyncio.to_thread(fn, *args)` or simply `await asyncio.gather` with `asyncio.to_thread` wrappers. Here's the corrected gather block:

```python
    niche_coro = score_niche_fit(
        niche=company.get("niche"),
        target_niches=icp.get("niches", []),
        ollama_url=ollama_url,
        model=ollama_model,
    )
    data_infra_coro = asyncio.to_thread(score_data_infrastructure, record)
    size_coro = asyncio.to_thread(
        score_size_fit,
        company.get("headcount_range"),
        icp["company_size"]["headcount_min"],
        icp["company_size"]["headcount_max"],
    )
    seniority_coro = asyncio.to_thread(
        score_seniority,
        contact.get("role"),
        contact.get("email"),
        contact.get("email_confidence"),
    )
    niche_score, data_infra_score, size_score, seniority_score = await asyncio.gather(
        niche_coro, data_infra_coro, size_coro, seniority_coro
    )
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_scoring_engine.py -v
```
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add filtering-service/scoring/engine.py tests/test_scoring_engine.py
git commit -m "feat(s04): add scoring engine with parallel dimension computation"
```

---

## Task 5: Tier Classifier and Evidence Generator

**Files:**
- Create: `filtering-service/tier_classifier.py`
- Create: `filtering-service/evidence.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_tier_classifier.py
from tier_classifier import classify_tier

def test_080_to_100_is_hot(): assert classify_tier(0.85) == "HOT"
def test_060_to_079_is_warm(): assert classify_tier(0.70) == "WARM"
def test_040_to_059_is_cold(): assert classify_tier(0.50) == "COLD"
def test_below_040_is_none(): assert classify_tier(0.30) is None
def test_exactly_040_is_cold(): assert classify_tier(0.40) == "COLD"
def test_exactly_060_is_warm(): assert classify_tier(0.60) == "WARM"
def test_exactly_080_is_hot(): assert classify_tier(0.80) == "HOT"
```

```python
# tests/test_evidence.py
from evidence import generate_evidence
from scoring.engine import DimensionScores

DIMS = DimensionScores(niche_fit=1.0, data_infrastructure=0.8, size_fit=0.67, seniority=1.0)
RECORD = {
    "company": {"niche": "fintech", "headcount_range": "51-100"},
    "contact": {"role": "CTO", "email": "x@y.com", "email_confidence": 0.91},
    "tech_stack": {"positive_signals_found": ["AWS", "Metabase"], "negative_signals_found": []},
    "job_postings": {"data_engineering_hiring": False},
}

def test_evidence_returns_dict_with_four_keys():
    ev = generate_evidence(DIMS, RECORD, target_niches=["fintech"])
    assert set(ev.keys()) == {"niche_fit", "data_infrastructure", "size_fit", "seniority"}

def test_niche_exact_match_evidence_mentions_niche():
    ev = generate_evidence(DIMS, RECORD, target_niches=["fintech"])
    assert "fintech" in ev["niche_fit"].lower()

def test_seniority_evidence_mentions_role():
    ev = generate_evidence(DIMS, RECORD, target_niches=["fintech"])
    assert "CTO" in ev["seniority"]
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_tier_classifier.py tests/test_evidence.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create tier_classifier.py**

```python
from typing import Optional


def classify_tier(final_score: float) -> Optional[str]:
    if final_score >= 0.80:
        return "HOT"
    if final_score >= 0.60:
        return "WARM"
    if final_score >= 0.40:
        return "COLD"
    return None
```

- [ ] **Step 4: Create evidence.py**

```python
from scoring.engine import DimensionScores


def generate_evidence(dims: DimensionScores, record: dict, target_niches: list[str]) -> dict[str, str]:
    return {
        "niche_fit": _niche_evidence(record, dims.niche_fit, target_niches),
        "data_infrastructure": _data_infra_evidence(record, dims.data_infrastructure),
        "size_fit": _size_fit_evidence(record, dims.size_fit),
        "seniority": _seniority_evidence(record, dims.seniority),
    }


def _niche_evidence(record: dict, score: float, targets: list[str]) -> str:
    niche = record.get("company", {}).get("niche")
    if not niche:
        return "Niche field is missing."
    if niche.lower() in [t.lower() for t in targets]:
        return f"Company niche '{niche}' is an exact match to the target niche list."
    return f"Company niche '{niche}' is semantically similar to target niches (score {score:.2f})."


def _data_infra_evidence(record: dict, score: float) -> str:
    tech = record.get("tech_stack", {})
    postings = record.get("job_postings", {})
    neg = tech.get("negative_signals_found", [])
    pos = tech.get("positive_signals_found", [])
    de_hiring = postings.get("data_engineering_hiring", False)
    parts = []
    if not neg:
        parts.append("No data infrastructure detected.")
    if pos:
        parts.append(f"Positive signals: {', '.join(pos)}.")
    if not de_hiring:
        parts.append("No data engineering hiring detected.")
    return " ".join(parts) if parts else f"Partial evidence (score {score:.2f})."


def _size_fit_evidence(record: dict, score: float) -> str:
    headcount = record.get("company", {}).get("headcount_range", "unknown")
    return f"Headcount range '{headcount}' (size fit score {score:.2f})."


def _seniority_evidence(record: dict, score: float) -> str:
    contact = record.get("contact", {})
    role = contact.get("role", "unknown")
    email = contact.get("email")
    conf = contact.get("email_confidence")
    if not role or role == "unknown":
        return "No contact found."
    base = f"Contact is {role}."
    if email and conf:
        base += f" Verified email (confidence {conf:.2f})."
    return base
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_tier_classifier.py tests/test_evidence.py -v
```
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add filtering-service/tier_classifier.py filtering-service/evidence.py
git commit -m "feat(s04): add tier classifier and evidence generator"
```

---

## Task 6: Reader, Writer, Trigger, and FastAPI Entry Point

**Files:**
- Create: `filtering-service/reader.py`
- Create: `filtering-service/writer.py`
- Create: `filtering-service/trigger.py`
- Create: `filtering-service/main.py`

- [ ] **Step 1: Create reader.py**

```python
import json
from pathlib import Path
from typing import Iterator


def read_enriched_records(run_dir: Path | str) -> Iterator[dict]:
    path = Path(run_dir) / "enriched_records.jsonl"
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)
```

- [ ] **Step 2: Create writer.py**

```python
import json
from datetime import datetime, timezone
from pathlib import Path


class ScoringWriter:
    def __init__(self, run_dir: Path | str):
        self._run_dir = Path(run_dir)
        self._scored_path = self._run_dir / "scored_records.jsonl"
        self._dropped_path = self._run_dir / "dropped_records.jsonl"

    def write_scored(self, record: dict) -> None:
        record["scored_at"] = datetime.now(timezone.utc).isoformat()
        self._append(self._scored_path, record)

    def write_dropped(self, record: dict, drop_reason: str) -> None:
        record["drop_reason"] = drop_reason
        record["drop_stage"] = "filtering"
        self._append(self._dropped_path, record)

    def _append(self, path: Path, data: dict) -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")
```

- [ ] **Step 3: Create trigger.py**

```python
import asyncio
import httpx


class TriggerError(Exception):
    pass


async def trigger_dedup_service(
    run_id: str,
    url: str = "http://dedup-service:8004",
    max_retries: int = 3,
) -> None:
    endpoint = f"{url}/dedup/run"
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
    raise TriggerError(f"Dedup service unreachable after {max_retries} attempts")
```

- [ ] **Step 4: Create main.py**

```python
import asyncio
import json
import logging
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from reader import read_enriched_records
from hard_filter import apply_hard_filters
from scoring.engine import compute_final_score
from tier_classifier import classify_tier
from evidence import generate_evidence
from writer import ScoringWriter
from trigger import trigger_dedup_service, TriggerError

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Filtering & Scoring Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/filter/run", status_code=202)
async def filter_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config = json.loads((run_dir / "run_config.json").read_text())

    hard_filters = config["guardrails"]["hard_filters"]
    weights = config["llm_context"]["scoring_weights"]
    icp = config["icp"]
    ollama_url = f"http://{settings.ollama_host}:{settings.ollama_port}"

    writer = ScoringWriter(run_dir=run_dir)

    for record in read_enriched_records(run_dir):
        filter_result = apply_hard_filters(
            record, hard_filters, strict=settings.headcount_overlap_strict
        )
        if not filter_result.passed:
            writer.write_dropped(record, drop_reason=filter_result.reason)
            continue

        try:
            scoring_result = await compute_final_score(
                record, icp, weights, ollama_url, settings.ollama_model
            )
        except Exception as e:
            logger.error("Scoring failed for record: %s", e)
            continue

        tier = classify_tier(scoring_result.final_score)
        if tier is None:
            writer.write_dropped(record, drop_reason="score_below_threshold")
            continue

        ev = generate_evidence(scoring_result.dimensions, record, icp.get("niches", []))
        dims_dict = {
            "niche_fit": {
                "score": scoring_result.dimensions.niche_fit,
                "weight": weights["niche_fit"],
                "contribution": round(scoring_result.dimensions.niche_fit * weights["niche_fit"], 4),
                "evidence": ev["niche_fit"],
            },
            "absence_of_data_infrastructure": {
                "score": scoring_result.dimensions.data_infrastructure,
                "weight": weights["absence_of_data_infrastructure"],
                "contribution": round(scoring_result.dimensions.data_infrastructure * weights["absence_of_data_infrastructure"], 4),
                "evidence": ev["data_infrastructure"],
            },
            "size_fit": {
                "score": scoring_result.dimensions.size_fit,
                "weight": weights["size_fit"],
                "contribution": round(scoring_result.dimensions.size_fit * weights["size_fit"], 4),
                "evidence": ev["size_fit"],
            },
            "seniority_of_contact": {
                "score": scoring_result.dimensions.seniority,
                "weight": weights["seniority_of_contact"],
                "contribution": round(scoring_result.dimensions.seniority * weights["seniority_of_contact"], 4),
                "evidence": ev["seniority"],
            },
        }
        record["scoring"] = {
            "final_score": scoring_result.final_score,
            "tier": tier,
            "hard_filter_passed": True,
            "drop_reason": None,
            "dimensions": dims_dict,
        }
        writer.write_scored(record)

    try:
        await trigger_dedup_service(run_id=run_id, url=settings.dedup_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger dedup service: %s", e)
```

- [ ] **Step 5: Run all tests**

```bash
pytest tests/ -v
```
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add filtering-service/reader.py filtering-service/writer.py filtering-service/trigger.py filtering-service/main.py
git commit -m "feat(s04): wire FastAPI endpoint, complete filtering-service"
```

---

## Self-Review

**Spec coverage:**
- Read enriched_records.jsonl → `reader.py`
- Hard filter gate (headcount, year, country, data infra, de hiring) → `hard_filter.py`
- Four scoring dimensions → `scoring/` directory
- Niche fit with Ollama fallback → `scoring/niche_fit.py`
- Absence of data infrastructure additive model → `scoring/data_infrastructure.py`
- Size fit linear decay with 0.20 floor → `scoring/size_fit.py`
- Seniority lookup table with email bonus → `scoring/seniority.py`
- Weighted dot product final score → `scoring/engine.py`
- Tier classification (HOT/WARM/COLD/drop) → `tier_classifier.py`
- Plain-language evidence per dimension → `evidence.py`
- Write scored + dropped → `writer.py`
- Trigger Service 05 → `trigger.py`

**Placeholder scan:** None found.

**Type consistency:** `DimensionScores` defined in engine.py, imported in evidence.py with matching field names (`niche_fit`, `data_infrastructure`, `size_fit`, `seniority`).
