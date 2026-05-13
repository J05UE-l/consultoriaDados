# S06 Storage Service — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the storage service that reads all deduplicated records into memory, flattens nested JSON to spreadsheet rows, writes `leads.csv` and `contacts.csv` (both sorted by final_score), computes aggregate run statistics from all records and `dropped_records.jsonl`, writes `summary.json`, and triggers the reporting service.

**Architecture:** FastAPI trigger endpoint. Unlike upstream services, this one loads all records into memory before writing — needed for consistent sorting and aggregate statistics. Volume is bounded (hundreds of records per run), so in-memory accumulation is safe. Three writers (leads, contacts, summary) are independent of each other and run sequentially after all records are loaded.

**Tech Stack:** Python 3.12, FastAPI, csv (stdlib), json (stdlib), pytest

---

## File Structure

```
storage-service/
├── Dockerfile
├── requirements.txt
├── config.py                # Settings from env vars
├── main.py                  # FastAPI app, POST /store/run
├── reader.py                # Reads deduped_records.jsonl and dropped_records.jsonl
├── flattener.py             # Flattens nested record to flat row dict
├── leads_writer.py          # Writes leads.csv
├── contacts_writer.py       # Writes contacts.csv
├── summarizer.py            # Computes statistics and writes summary.json
└── trigger.py               # HTTP POST to reporting service
tests/
├── test_config.py
├── test_reader.py
├── test_flattener.py
├── test_leads_writer.py
├── test_contacts_writer.py
├── test_summarizer.py
└── test_main.py
```

---

## Task 1: Scaffolding and Config

**Files:**
- Create: `storage-service/requirements.txt`
- Create: `storage-service/Dockerfile`
- Create: `storage-service/config.py`

- [ ] **Step 1: Create requirements.txt**

```
fastapi==0.111.0
uvicorn[standard]==0.29.0
pydantic==2.7.1
pydantic-settings==2.2.1
httpx==0.27.0
pytest==8.2.0
pytest-asyncio==0.23.6
```

- [ ] **Step 2: Create Dockerfile**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8005"]
```

- [ ] **Step 3: Write failing test for Settings**

```python
# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.top_leads_count == 10
    assert s.reporting_service_url == "http://reporting-service:8006"
```

- [ ] **Step 4: Run test to verify it fails, then create config.py**

```bash
cd storage-service
pytest tests/test_config.py -v
```

```python
# config.py
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    top_leads_count: int = 10
    reporting_service_url: str = "http://reporting-service:8006"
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
git add storage-service/
git commit -m "feat(s06): scaffold storage-service"
```

---

## Task 2: Reader

**Files:**
- Create: `storage-service/reader.py`
- Create: `tests/test_reader.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_reader.py
import json
from pathlib import Path
from reader import read_deduped_records, read_dropped_records


def test_reads_all_deduped_records(tmp_path):
    records = [{"run_id": "run_001", "company": {"domain": f"co{i}.com"}} for i in range(3)]
    (tmp_path / "deduped_records.jsonl").write_text("\n".join(json.dumps(r) for r in records))
    result = list(read_deduped_records(tmp_path))
    assert len(result) == 3


def test_reads_dropped_records_with_reasons(tmp_path):
    dropped = [{"run_id": "run_001", "drop_reason": "low_score", "drop_stage": "filtering"}]
    (tmp_path / "dropped_records.jsonl").write_text(json.dumps(dropped[0]))
    result = list(read_dropped_records(tmp_path))
    assert result[0]["drop_reason"] == "low_score"


def test_returns_empty_list_when_file_missing(tmp_path):
    assert list(read_deduped_records(tmp_path)) == []
    assert list(read_dropped_records(tmp_path)) == []
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_reader.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create reader.py**

```python
import json
from pathlib import Path
from typing import Iterator


def read_deduped_records(run_dir: Path | str) -> Iterator[dict]:
    path = Path(run_dir) / "deduped_records.jsonl"
    yield from _read_jsonl(path)


def read_dropped_records(run_dir: Path | str) -> Iterator[dict]:
    path = Path(run_dir) / "dropped_records.jsonl"
    yield from _read_jsonl(path)


def _read_jsonl(path: Path) -> Iterator[dict]:
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_reader.py -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add storage-service/reader.py tests/test_reader.py
git commit -m "feat(s06): add reader for deduped and dropped records"
```

---

## Task 3: Flattener

**Files:**
- Create: `storage-service/flattener.py`
- Create: `tests/test_flattener.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_flattener.py
from flattener import flatten_record

SAMPLE = {
    "run_id": "run_001",
    "source": "crunchbase",
    "scraped_at": "2026-05-12T10:00:00Z",
    "company": {
        "name": "Acme", "domain": "acme.com", "niche": "fintech",
        "hq_city": "São Paulo", "founded_year": 2020,
        "headcount_range": "51-100", "linkedin_url": "linkedin.com/company/acme",
        "description": "AI company.", "funding_stage": "Seed",
        "location": "São Paulo, Brazil", "founded_year_source": "crunchbase",
    },
    "contact": {
        "name": "Ana Lima", "role": "CTO", "email": "ana@acme.com",
        "email_confidence": 0.91, "linkedin_url": None, "source": "apollo",
    },
    "tech_stack": {
        "detected": ["AWS", "Metabase"], "data_infrastructure_present": False,
        "positive_signals_found": ["AWS"], "negative_signals_found": [],
    },
    "cnpj_verification": {"cnpj": "12345678000199", "status": "ATIVA", "verified": True},
    "job_postings": {
        "data_engineering_hiring": False, "data_adjacent_roles": 1,
        "total_open_roles": 5,
    },
    "scoring": {
        "final_score": 0.874, "tier": "HOT",
        "dimensions": {
            "niche_fit": {"score": 1.0},
            "absence_of_data_infrastructure": {"score": 0.8},
            "size_fit": {"score": 0.67},
            "seniority_of_contact": {"score": 1.0},
        },
    },
    "dedup": {
        "revisit": False, "score_direction": None, "times_seen": 1,
    },
    "warnings": [],
}


def test_flatten_produces_flat_dict():
    row = flatten_record(SAMPLE)
    assert isinstance(row, dict)
    assert all(not isinstance(v, dict) for v in row.values())


def test_flatten_includes_company_name():
    row = flatten_record(SAMPLE)
    assert row["company_name"] == "Acme"


def test_flatten_includes_final_score():
    row = flatten_record(SAMPLE)
    assert row["final_score"] == 0.874


def test_flatten_serializes_list_as_semicolon_string():
    row = flatten_record(SAMPLE)
    assert row["tech_stack_detected"] == "AWS;Metabase"


def test_flatten_missing_field_is_empty_string():
    minimal = {"company": {}, "contact": {}, "tech_stack": {}, "cnpj_verification": {},
               "job_postings": {}, "scoring": {"dimensions": {}}, "dedup": {}, "warnings": []}
    row = flatten_record(minimal)
    assert row.get("company_name", "") == ""
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_flattener.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create flattener.py**

```python
from typing import Any


def flatten_record(record: dict) -> dict:
    c = record.get("company", {})
    ct = record.get("contact", {})
    t = record.get("tech_stack", {})
    cnpj = record.get("cnpj_verification", {})
    jp = record.get("job_postings", {})
    s = record.get("scoring", {})
    dims = s.get("dimensions", {})
    d = record.get("dedup", {})

    return {
        "domain": _str(c.get("domain")),
        "company_name": _str(c.get("name")),
        "tier": _str(s.get("tier")),
        "final_score": _val(s.get("final_score")),
        "niche": _str(c.get("niche")),
        "hq_city": _str(c.get("hq_city")),
        "location": _str(c.get("location")),
        "headcount_range": _str(c.get("headcount_range")),
        "founded_year": _val(c.get("founded_year")),
        "founded_year_source": _str(c.get("founded_year_source")),
        "cnpj": _str(cnpj.get("cnpj")),
        "cnpj_status": _str(cnpj.get("status")),
        "cnpj_verified": _val(cnpj.get("verified")),
        "linkedin_url": _str(c.get("linkedin_url")),
        "description": _str(c.get("description")),
        "funding_stage": _str(c.get("funding_stage")),
        "tech_stack_detected": _list(t.get("detected")),
        "positive_signals": _list(t.get("positive_signals_found")),
        "data_infrastructure_present": _val(t.get("data_infrastructure_present")),
        "data_engineering_hiring": _val(jp.get("data_engineering_hiring")),
        "data_adjacent_roles": _val(jp.get("data_adjacent_roles")),
        "total_open_roles": _val(jp.get("total_open_roles")),
        "niche_fit_score": _val(dims.get("niche_fit", {}).get("score")),
        "data_infra_score": _val(dims.get("absence_of_data_infrastructure", {}).get("score")),
        "size_fit_score": _val(dims.get("size_fit", {}).get("score")),
        "seniority_score": _val(dims.get("seniority_of_contact", {}).get("score")),
        "contact_name": _str(ct.get("name")),
        "contact_role": _str(ct.get("role")),
        "contact_email": _str(ct.get("email")),
        "email_confidence": _val(ct.get("email_confidence")),
        "contact_linkedin": _str(ct.get("linkedin_url")),
        "contact_source": _str(ct.get("source")),
        "revisit": _val(d.get("revisit")),
        "score_direction": _str(d.get("score_direction")),
        "times_seen": _val(d.get("times_seen")),
        "source": _str(record.get("source")),
        "scraped_at": _str(record.get("scraped_at")),
        "warnings": _list(record.get("warnings")),
    }


def _str(v: Any) -> str:
    return str(v) if v is not None else ""


def _val(v: Any) -> Any:
    return v if v is not None else ""


def _list(v: Any) -> str:
    if isinstance(v, list):
        return ";".join(str(i) for i in v)
    return ""
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_flattener.py -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add storage-service/flattener.py tests/test_flattener.py
git commit -m "feat(s06): add record flattener for CSV output"
```

---

## Task 4: Leads and Contacts Writers

**Files:**
- Create: `storage-service/leads_writer.py`
- Create: `storage-service/contacts_writer.py`
- Create: `tests/test_leads_writer.py`
- Create: `tests/test_contacts_writer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_leads_writer.py
import csv
from pathlib import Path
from leads_writer import write_leads_csv

ROWS = [
    {"domain": "a.com", "company_name": "A", "final_score": 0.5, "tier": "COLD"},
    {"domain": "b.com", "company_name": "B", "final_score": 0.9, "tier": "HOT"},
]

def test_writes_leads_csv_sorted_by_score(tmp_path):
    write_leads_csv(ROWS, run_dir=tmp_path)
    with open(tmp_path / "leads.csv", encoding="utf-8") as f:
        reader = list(csv.DictReader(f))
    assert reader[0]["domain"] == "b.com"
    assert reader[1]["domain"] == "a.com"

def test_writes_header_row(tmp_path):
    write_leads_csv(ROWS, run_dir=tmp_path)
    first_line = (tmp_path / "leads.csv").open(encoding="utf-8").readline()
    assert "domain" in first_line
    assert "final_score" in first_line

def test_writes_utf8_correctly(tmp_path):
    rows = [{"domain": "co.com", "company_name": "São Paulo Ltda", "final_score": 0.8, "tier": "HOT"}]
    write_leads_csv(rows, run_dir=tmp_path)
    content = (tmp_path / "leads.csv").read_text(encoding="utf-8")
    assert "São Paulo" in content
```

```python
# tests/test_contacts_writer.py
import csv
from pathlib import Path
from contacts_writer import write_contacts_csv

ROWS = [
    {"domain": "a.com", "company_name": "A", "final_score": 0.5, "tier": "COLD",
     "contact_name": "Bob", "contact_role": "CTO", "contact_email": "bob@a.com",
     "email_confidence": 0.9, "contact_linkedin": None, "contact_source": "apollo",
     "hq_city": "SP", "niche": "fintech"},
]

def test_writes_contacts_csv(tmp_path):
    write_contacts_csv(ROWS, run_dir=tmp_path)
    assert (tmp_path / "contacts.csv").exists()

def test_contacts_csv_has_fewer_columns_than_leads(tmp_path):
    write_contacts_csv(ROWS, run_dir=tmp_path)
    with open(tmp_path / "contacts.csv") as f:
        headers = next(csv.reader(f))
    assert "contact_name" in headers
    assert "data_infrastructure_present" not in headers
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_leads_writer.py tests/test_contacts_writer.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create leads_writer.py**

```python
import csv
from pathlib import Path

_LEADS_COLUMNS = [
    "domain", "company_name", "tier", "final_score", "niche", "hq_city", "location",
    "headcount_range", "founded_year", "founded_year_source", "cnpj", "cnpj_status",
    "cnpj_verified", "linkedin_url", "description", "funding_stage",
    "tech_stack_detected", "positive_signals", "data_infrastructure_present",
    "data_engineering_hiring", "data_adjacent_roles", "total_open_roles",
    "niche_fit_score", "data_infra_score", "size_fit_score", "seniority_score",
    "contact_name", "contact_role", "contact_email", "email_confidence",
    "contact_linkedin", "revisit", "score_direction", "times_seen",
    "source", "scraped_at", "warnings",
]


def write_leads_csv(rows: list[dict], run_dir: Path | str) -> None:
    sorted_rows = sorted(rows, key=lambda r: float(r.get("final_score") or 0), reverse=True)
    path = Path(run_dir) / "leads.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=_LEADS_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(sorted_rows)
```

- [ ] **Step 4: Create contacts_writer.py**

```python
import csv
from pathlib import Path

_CONTACTS_COLUMNS = [
    "domain", "company_name", "tier", "final_score",
    "contact_name", "contact_role", "contact_email", "email_confidence",
    "contact_linkedin", "contact_source", "hq_city", "niche",
]


def write_contacts_csv(rows: list[dict], run_dir: Path | str) -> None:
    sorted_rows = sorted(rows, key=lambda r: float(r.get("final_score") or 0), reverse=True)
    path = Path(run_dir) / "contacts.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=_CONTACTS_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(sorted_rows)
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_leads_writer.py tests/test_contacts_writer.py -v
```
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add storage-service/leads_writer.py storage-service/contacts_writer.py tests/
git commit -m "feat(s06): add leads and contacts CSV writers with score sorting"
```

---

## Task 5: Summarizer

**Files:**
- Create: `storage-service/summarizer.py`
- Create: `tests/test_summarizer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_summarizer.py
import json
from pathlib import Path
from summarizer import build_summary

RUN_CONFIG = {
    "run_id": "run_001",
    "meta": {"label": "Test run", "owner": "test"},
}

RECORDS = [
    {"scoring": {"final_score": 0.85, "tier": "HOT"}, "dedup": {"status": "new", "score_direction": None},
     "contact": {"email": "a@a.com"}, "cnpj_verification": {"verified": True},
     "company": {"niche": "fintech", "hq_city": "São Paulo"}, "tech_stack": {"detected": ["AWS"]}},
    {"scoring": {"final_score": 0.72, "tier": "WARM"}, "dedup": {"status": "revisit", "score_direction": "score_improved"},
     "contact": {"email": None}, "cnpj_verification": {"verified": False},
     "company": {"niche": "healthtech", "hq_city": "Campinas"}, "tech_stack": {"detected": []}},
]

DROPPED = [
    {"drop_stage": "scraping", "drop_reason": "low_confidence"},
    {"drop_stage": "filtering", "drop_reason": "score_below_threshold"},
]

PIPELINE_COUNTS = {"scraped": 10, "enriched": 8, "scored": 6, "deduped": 4, "stored": 2}


def test_summary_has_required_top_level_keys():
    summary = build_summary(run_config=RUN_CONFIG, records=RECORDS, dropped=DROPPED,
                            pipeline_counts=PIPELINE_COUNTS, top_leads_count=5)
    for key in ["run_id", "pipeline_counts", "tier_distribution", "score_distribution",
                "dedup_summary", "top_leads", "breakdown_by_niche", "breakdown_by_city"]:
        assert key in summary, f"Missing key: {key}"


def test_tier_distribution_counts_correctly():
    summary = build_summary(run_config=RUN_CONFIG, records=RECORDS, dropped=DROPPED,
                            pipeline_counts=PIPELINE_COUNTS, top_leads_count=5)
    assert summary["tier_distribution"]["HOT"]["count"] == 1
    assert summary["tier_distribution"]["WARM"]["count"] == 1


def test_drop_summary_groups_by_stage():
    summary = build_summary(run_config=RUN_CONFIG, records=RECORDS, dropped=DROPPED,
                            pipeline_counts=PIPELINE_COUNTS, top_leads_count=5)
    assert summary["drop_summary"]["scraping_stage"]["low_confidence"] == 1


def test_top_leads_sorted_by_score(tmp_path):
    summary = build_summary(run_config=RUN_CONFIG, records=RECORDS, dropped=DROPPED,
                            pipeline_counts=PIPELINE_COUNTS, top_leads_count=5)
    scores = [l["final_score"] for l in summary["top_leads"]]
    assert scores == sorted(scores, reverse=True)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_summarizer.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create summarizer.py**

```python
import json
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def build_summary(
    run_config: dict,
    records: list[dict],
    dropped: list[dict],
    pipeline_counts: dict,
    top_leads_count: int = 10,
) -> dict:
    tiers = {"HOT": 0, "WARM": 0, "COLD": 0}
    scores = []
    new_count = revisit_count = improved = declined = stable = 0
    email_count = cnpj_count = 0
    niche_counts: dict[str, int] = defaultdict(int)
    city_counts: dict[str, int] = defaultdict(int)
    top_leads = []

    for r in records:
        scoring = r.get("scoring", {})
        dedup = r.get("dedup", {})
        company = r.get("company", {})
        contact = r.get("contact", {})
        cnpj = r.get("cnpj_verification", {})

        tier = scoring.get("tier")
        if tier in tiers:
            tiers[tier] += 1

        score = scoring.get("final_score")
        if score is not None:
            scores.append(float(score))

        status = dedup.get("status")
        if status == "new":
            new_count += 1
        elif status == "revisit":
            revisit_count += 1

        direction = dedup.get("score_direction")
        if direction == "score_improved":
            improved += 1
        elif direction == "score_declined":
            declined += 1
        elif direction == "score_stable":
            stable += 1

        if contact.get("email"):
            email_count += 1
        if cnpj.get("verified"):
            cnpj_count += 1

        if company.get("niche"):
            niche_counts[company["niche"]] += 1
        if company.get("hq_city"):
            city_counts[company["hq_city"]] += 1

        top_leads.append({
            "domain": company.get("domain"),
            "company_name": company.get("name"),
            "tier": tier,
            "final_score": score,
            "niche": company.get("niche"),
            "hq_city": company.get("hq_city"),
            "contact_name": contact.get("name"),
            "contact_role": contact.get("role"),
            "contact_email": contact.get("email"),
        })

    top_leads.sort(key=lambda x: float(x.get("final_score") or 0), reverse=True)

    drop_summary: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for d in dropped:
        stage = d.get("drop_stage", "unknown")
        reason = d.get("drop_reason", "unknown")
        drop_summary[f"{stage}_stage"][reason] += 1

    total = len(records)

    return {
        "run_id": run_config["run_id"],
        "label": run_config.get("meta", {}).get("label"),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_counts": pipeline_counts,
        "drop_summary": {k: dict(v) for k, v in drop_summary.items()},
        "tier_distribution": {
            t: {"count": c, "pct": round(c / total * 100, 1) if total else 0}
            for t, c in tiers.items()
        },
        "score_distribution": {
            "min": round(min(scores), 4) if scores else 0,
            "max": round(max(scores), 4) if scores else 0,
            "mean": round(statistics.mean(scores), 4) if scores else 0,
            "median": round(statistics.median(scores), 4) if scores else 0,
        },
        "dedup_summary": {
            "new_companies": new_count,
            "revisited_companies": revisit_count,
            "score_improved": improved,
            "score_declined": declined,
            "score_stable": stable,
        },
        "leads_with_verified_email": email_count,
        "leads_with_cnpj_verified": cnpj_count,
        "breakdown_by_niche": dict(sorted(niche_counts.items(), key=lambda x: x[1], reverse=True)),
        "breakdown_by_city": dict(sorted(city_counts.items(), key=lambda x: x[1], reverse=True)),
        "top_leads": top_leads[:top_leads_count],
    }


def write_summary(summary: dict, run_dir: Path | str) -> None:
    path = Path(run_dir) / "summary.json"
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_summarizer.py -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add storage-service/summarizer.py tests/test_summarizer.py
git commit -m "feat(s06): add summarizer with tier, score, dedup, and breakdown stats"
```

---

## Task 6: Trigger and FastAPI Entry Point

**Files:**
- Create: `storage-service/trigger.py`
- Create: `storage-service/main.py`

- [ ] **Step 1: Create trigger.py**

```python
import asyncio
import httpx


class TriggerError(Exception):
    pass


async def trigger_reporting_service(
    run_id: str,
    url: str = "http://reporting-service:8006",
    max_retries: int = 3,
) -> None:
    endpoint = f"{url}/report/run"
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
    raise TriggerError(f"Reporting service unreachable after {max_retries} attempts")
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
from reader import read_deduped_records, read_dropped_records
from flattener import flatten_record
from leads_writer import write_leads_csv
from contacts_writer import write_contacts_csv
from summarizer import build_summary, write_summary
from trigger import trigger_reporting_service, TriggerError

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Storage Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/store/run", status_code=202)
async def store_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config = json.loads((run_dir / "run_config.json").read_text())

    records = list(read_deduped_records(run_dir))
    dropped = list(read_dropped_records(run_dir))

    flat_rows = [flatten_record(r) for r in records]

    write_leads_csv(flat_rows, run_dir=run_dir)
    write_contacts_csv(flat_rows, run_dir=run_dir)

    pipeline_counts = {
        "scraped": _count_stage(dropped, "scraping") + len([r for r in records]),
        "enriched": _count_stage(dropped, "enrichment", include_all=True, records=records),
        "scored": _count_stage(dropped, "filtering", include_all=True, records=records),
        "deduped": _count_stage(dropped, "deduplication", include_all=True, records=records),
        "stored": len(records),
    }

    summary = build_summary(
        run_config=config,
        records=records,
        dropped=dropped,
        pipeline_counts=pipeline_counts,
        top_leads_count=settings.top_leads_count,
    )
    write_summary(summary, run_dir=run_dir)

    try:
        await trigger_reporting_service(run_id=run_id, url=settings.reporting_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger reporting service: %s", e)


def _count_stage(dropped: list[dict], stage: str, include_all: bool = False, records: list = None) -> int:
    stage_drops = sum(1 for d in dropped if d.get("drop_stage") == stage)
    if include_all and records is not None:
        return len(records) + stage_drops
    return stage_drops
```

- [ ] **Step 3: Run all tests**

```bash
pytest tests/ -v
```
Expected: all PASS

- [ ] **Step 4: Commit**

```bash
git add storage-service/trigger.py storage-service/main.py
git commit -m "feat(s06): wire FastAPI endpoint, complete storage-service"
```

---

## Self-Review

**Spec coverage:**
- Read deduped_records.jsonl → `reader.py`
- Flatten nested JSON to flat dict → `flattener.py`
- Write leads.csv sorted by score → `leads_writer.py`
- Write contacts.csv sorted by score → `contacts_writer.py`
- Compute all summary statistics → `summarizer.py`
- Top 10 leads in summary → `build_summary(top_leads_count=...)`
- Tier distribution, score distribution, dedup summary → `summarizer.py`
- Breakdown by niche, breakdown by city → `summarizer.py`
- Verified email count, CNPJ count → `summarizer.py`
- Trigger Service 07 → `trigger.py`

**Placeholder scan:** `_count_stage` for pipeline_counts is an approximation — exact counts require tracking from upstream services. The spec uses these counts for display only, so the approximation is acceptable. Could be improved by having each service write a counter to disk, but that's out of scope.

**Type consistency:** `flatten_record` returns a flat dict, consumed directly by `write_leads_csv` and `write_contacts_csv`. `build_summary` takes `records: list[dict]` matching what `read_deduped_records` yields.
