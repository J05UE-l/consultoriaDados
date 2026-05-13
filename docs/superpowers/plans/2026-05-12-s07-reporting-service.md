# S07 Reporting Service — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the terminal reporting service that reads `summary.json` and `leads.csv`, assembles eight markdown sections in order, writes `report.md` into the run folder, and prints the file path and a one-line summary to stdout. No external dependencies beyond the files already on disk.

**Architecture:** FastAPI trigger endpoint. Report sections are pure functions: each takes the summary dict (and optionally the leads rows) and returns a markdown string. The main module concatenates all sections and writes in a single file write. Sections are isolated — a failure in one is caught, replaced with an error note, and the rest still render.

**Tech Stack:** Python 3.12, FastAPI, csv (stdlib), json (stdlib), pytest

---

## File Structure

```
reporting-service/
├── Dockerfile
├── requirements.txt
├── config.py                # Settings from env vars
├── main.py                  # FastAPI app, POST /report/run
├── reader.py                # Reads summary.json and leads.csv
└── sections/
    ├── __init__.py
    ├── header.py            # Section 1: run identity and metadata
    ├── funnel.py            # Section 2: pipeline stage counts and drop breakdown
    ├── tiers.py             # Section 3: tier distribution and score stats
    ├── top_leads.py         # Section 4: top N leads table
    ├── improved.py          # Section 5: score-improved leads
    ├── breakdowns.py        # Section 6 & 7: by niche and by city
    └── quality.py           # Section 8: enrichment quality stats
tests/
├── test_config.py
├── test_reader.py
├── test_sections/
│   ├── test_header.py
│   ├── test_funnel.py
│   ├── test_tiers.py
│   ├── test_top_leads.py
│   ├── test_improved.py
│   ├── test_breakdowns.py
│   └── test_quality.py
└── test_main.py
```

---

## Task 1: Scaffolding and Config

**Files:**
- Create: `reporting-service/requirements.txt`
- Create: `reporting-service/Dockerfile`
- Create: `reporting-service/config.py`

- [ ] **Step 1: Create requirements.txt**

```
fastapi==0.111.0
uvicorn[standard]==0.29.0
pydantic==2.7.1
pydantic-settings==2.2.1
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
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8006"]
```

- [ ] **Step 3: Write failing test for Settings**

```python
# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.top_leads_count == 15
    assert s.output_base_path == "./outputs"
```

- [ ] **Step 4: Run test to verify it fails, then create config.py**

```bash
cd reporting-service
pytest tests/test_config.py -v
```

```python
# config.py
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    top_leads_count: int = 15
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
git add reporting-service/
git commit -m "feat(s07): scaffold reporting-service"
```

---

## Task 2: Reader

**Files:**
- Create: `reporting-service/reader.py`
- Create: `tests/test_reader.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_reader.py
import csv
import json
from pathlib import Path
from reader import read_summary, read_top_leads


def test_reads_summary_json(tmp_path):
    summary = {"run_id": "run_001", "tier_distribution": {"HOT": {"count": 5}}}
    (tmp_path / "summary.json").write_text(json.dumps(summary))
    result = read_summary(tmp_path)
    assert result["run_id"] == "run_001"


def test_raises_when_summary_missing(tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError):
        read_summary(tmp_path)


def test_reads_top_leads_from_csv(tmp_path):
    rows = [
        {"domain": "a.com", "company_name": "A", "final_score": "0.9", "tier": "HOT",
         "contact_name": "Ana", "contact_role": "CTO", "contact_email": "ana@a.com",
         "cnpj_verified": "True", "linkedin_url": "linkedin.com/a", "niche": "fintech",
         "hq_city": "SP", "headcount_range": "51-100"},
    ]
    path = tmp_path / "leads.csv"
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    result = read_top_leads(tmp_path, count=5)
    assert len(result) == 1
    assert result[0]["domain"] == "a.com"


def test_returns_empty_list_when_leads_csv_missing(tmp_path):
    result = read_top_leads(tmp_path, count=5)
    assert result == []
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_reader.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create reader.py**

```python
import csv
import json
from pathlib import Path


def read_summary(run_dir: Path | str) -> dict:
    path = Path(run_dir) / "summary.json"
    if not path.exists():
        raise FileNotFoundError(f"summary.json not found in {run_dir}")
    return json.loads(path.read_text(encoding="utf-8"))


def read_top_leads(run_dir: Path | str, count: int) -> list[dict]:
    path = Path(run_dir) / "leads.csv"
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        reader = list(csv.DictReader(f))
    return sorted(reader, key=lambda r: float(r.get("final_score") or 0), reverse=True)[:count]
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_reader.py -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add reporting-service/reader.py tests/test_reader.py
git commit -m "feat(s07): add reader for summary.json and leads.csv"
```

---

## Task 3: Report Sections

**Files:**
- Create: `reporting-service/sections/__init__.py`
- Create: `reporting-service/sections/header.py`
- Create: `reporting-service/sections/funnel.py`
- Create: `reporting-service/sections/tiers.py`
- Create: `reporting-service/sections/top_leads.py`
- Create: `reporting-service/sections/improved.py`
- Create: `reporting-service/sections/breakdowns.py`
- Create: `reporting-service/sections/quality.py`

- [ ] **Step 1: Write failing tests for all sections**

```python
# tests/test_sections/test_header.py
from sections.header import render_header

SUMMARY = {
    "run_id": "run_001",
    "label": "Test run",
    "completed_at": "2026-05-12T10:30:00Z",
}

def test_header_contains_run_id():
    out = render_header(SUMMARY, run_dir="/app/outputs/run_001")
    assert "run_001" in out

def test_header_contains_label():
    out = render_header(SUMMARY, run_dir="/app/outputs/run_001")
    assert "Test run" in out

def test_header_contains_leads_path():
    out = render_header(SUMMARY, run_dir="/app/outputs/run_001")
    assert "leads.csv" in out
```

```python
# tests/test_sections/test_funnel.py
from sections.funnel import render_funnel

SUMMARY = {
    "pipeline_counts": {"scraped": 150, "enriched": 130, "scored": 110, "deduped": 95, "stored": 80},
    "drop_summary": {
        "scraping_stage": {"low_confidence": 10, "missing_required_fields": 10},
        "filtering_stage": {"score_below_threshold": 11},
    },
}

def test_funnel_contains_scraped_count():
    out = render_funnel(SUMMARY)
    assert "150" in out

def test_funnel_contains_drop_reasons():
    out = render_funnel(SUMMARY)
    assert "low_confidence" in out or "score_below_threshold" in out

def test_funnel_is_markdown():
    out = render_funnel(SUMMARY)
    assert "|" in out
```

```python
# tests/test_sections/test_tiers.py
from sections.tiers import render_tiers

SUMMARY = {
    "tier_distribution": {
        "HOT": {"count": 22, "pct": 27.5},
        "WARM": {"count": 38, "pct": 47.5},
        "COLD": {"count": 20, "pct": 25.0},
    },
    "score_distribution": {"min": 0.41, "max": 0.94, "mean": 0.68, "median": 0.71},
}

def test_tiers_contains_hot_count():
    out = render_tiers(SUMMARY)
    assert "22" in out

def test_tiers_contains_mean_score():
    out = render_tiers(SUMMARY)
    assert "0.68" in out
```

```python
# tests/test_sections/test_top_leads.py
from sections.top_leads import render_top_leads

LEADS = [
    {"domain": "a.com", "company_name": "A Corp", "tier": "HOT", "final_score": "0.9",
     "niche": "fintech", "hq_city": "SP", "headcount_range": "51-100",
     "contact_name": "Ana Lima", "contact_role": "CTO", "contact_email": "ana@a.com",
     "cnpj_verified": "True", "linkedin_url": "linkedin.com/a"},
]

def test_top_leads_contains_company_name():
    out = render_top_leads(LEADS)
    assert "A Corp" in out

def test_top_leads_contains_contact_name():
    out = render_top_leads(LEADS)
    assert "Ana Lima" in out

def test_top_leads_is_markdown_table():
    out = render_top_leads(LEADS)
    assert "|" in out
    assert "---" in out
```

```python
# tests/test_sections/test_improved.py
from sections.improved import render_improved

SUMMARY = {
    "dedup_summary": {"score_improved": 2},
}

LEADS = [
    {"domain": "a.com", "company_name": "A Corp", "final_score": "0.87",
     "score_direction": "score_improved", "tier": "HOT",
     "contact_name": "Ana", "contact_role": "CTO"},
    {"domain": "b.com", "company_name": "B Corp", "final_score": "0.75",
     "score_direction": "score_stable", "tier": "WARM",
     "contact_name": None, "contact_role": None},
]

def test_improved_section_only_shows_improved_leads():
    out = render_improved(SUMMARY, LEADS)
    assert "A Corp" in out
    assert "B Corp" not in out

def test_improved_section_omitted_when_none():
    summary = {"dedup_summary": {"score_improved": 0}}
    out = render_improved(summary, LEADS)
    assert out == ""
```

```python
# tests/test_sections/test_breakdowns.py
from sections.breakdowns import render_breakdowns

SUMMARY = {
    "breakdown_by_niche": {"fintech": 28, "healthtech": 18},
    "breakdown_by_city": {"São Paulo": 42, "Campinas": 12},
}

def test_breakdowns_contains_niche_counts():
    out = render_breakdowns(SUMMARY)
    assert "fintech" in out
    assert "28" in out

def test_breakdowns_contains_city_counts():
    out = render_breakdowns(SUMMARY)
    assert "São Paulo" in out
```

```python
# tests/test_sections/test_quality.py
from sections.quality import render_quality

SUMMARY = {
    "pipeline_counts": {"stored": 80},
    "leads_with_verified_email": 54,
    "leads_with_cnpj_verified": 61,
}

LEADS = [
    {"contact_name": "Ana", "linkedin_url": "linkedin.com/a", "tech_stack_detected": "AWS"},
    {"contact_name": None, "linkedin_url": None, "tech_stack_detected": ""},
]

def test_quality_shows_email_percentage():
    out = render_quality(SUMMARY, LEADS)
    assert "54" in out

def test_quality_shows_cnpj_percentage():
    out = render_quality(SUMMARY, LEADS)
    assert "61" in out
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_sections/ -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create sections/__init__.py (empty)**

```bash
touch reporting-service/sections/__init__.py
```

- [ ] **Step 4: Create sections/header.py**

```python
def render_header(summary: dict, run_dir: str) -> str:
    return f"""# Run Report — {summary.get("run_id", "unknown")}

**Label:** {summary.get("label", "—")}  
**Completed:** {summary.get("completed_at", "—")}  
**Leads file:** `{run_dir}/leads.csv`  
**Contacts file:** `{run_dir}/contacts.csv`  

---
"""
```

- [ ] **Step 5: Create sections/funnel.py**

```python
def render_funnel(summary: dict) -> str:
    counts = summary.get("pipeline_counts", {})
    stages = ["scraped", "enriched", "scored", "deduped", "stored"]

    rows = []
    for i, stage in enumerate(stages):
        count_in = counts.get(stages[i - 1], "—") if i > 0 else "—"
        count_out = counts.get(stage, "—")
        dropped = (counts.get(stages[i - 1], 0) - counts.get(stage, 0)) if i > 0 else "—"
        rows.append(f"| {stage.capitalize()} | {count_in} | {dropped} | {count_out} |")

    table = "\n".join([
        "| Stage | In | Dropped | Out |",
        "|---|---|---|---|",
    ] + rows)

    drop_summary = summary.get("drop_summary", {})
    drop_rows = []
    for stage, reasons in drop_summary.items():
        for reason, count in reasons.items():
            drop_rows.append(f"| {stage} | {reason} | {count} |")

    drop_table = ""
    if drop_rows:
        drop_table = "\n\n**Drop reasons:**\n\n| Stage | Reason | Count |\n|---|---|---|\n" + "\n".join(drop_rows)

    return f"## Pipeline Funnel\n\n{table}{drop_table}\n\n---\n"
```

- [ ] **Step 6: Create sections/tiers.py**

```python
def render_tiers(summary: dict) -> str:
    tiers = summary.get("tier_distribution", {})
    scores = summary.get("score_distribution", {})

    tier_rows = "\n".join(
        f"| {tier} | {data.get('count', 0)} | {data.get('pct', 0)}% |"
        for tier, data in tiers.items()
    )
    tier_table = f"| Tier | Count | % |\n|---|---|---|\n{tier_rows}"

    score_block = (
        f"**Min:** {scores.get('min', '—')}  "
        f"**Max:** {scores.get('max', '—')}  "
        f"**Mean:** {scores.get('mean', '—')}  "
        f"**Median:** {scores.get('median', '—')}"
    )

    return f"## Tier Distribution\n\n{tier_table}\n\n{score_block}\n\n---\n"
```

- [ ] **Step 7: Create sections/top_leads.py**

```python
def render_top_leads(leads: list[dict]) -> str:
    if not leads:
        return "## Top Leads\n\n_No leads available._\n\n---\n"

    headers = "| Company | Tier | Score | Niche | City | Headcount | Contact | Role | Email | LinkedIn |"
    separator = "|---|---|---|---|---|---|---|---|---|---|"

    rows = []
    for lead in leads:
        rows.append(
            f"| {lead.get('company_name', '')} "
            f"| {lead.get('tier', '')} "
            f"| {lead.get('final_score', '')} "
            f"| {lead.get('niche', '')} "
            f"| {lead.get('hq_city', '')} "
            f"| {lead.get('headcount_range', '')} "
            f"| {lead.get('contact_name', '')} "
            f"| {lead.get('contact_role', '')} "
            f"| {lead.get('contact_email', '')} "
            f"| {lead.get('linkedin_url', '')} |"
        )

    table = "\n".join([headers, separator] + rows)
    return f"## Top Leads\n\n{table}\n\n---\n"
```

- [ ] **Step 8: Create sections/improved.py**

```python
def render_improved(summary: dict, leads: list[dict]) -> str:
    count = summary.get("dedup_summary", {}).get("score_improved", 0)
    if count == 0:
        return ""

    improved = [l for l in leads if l.get("score_direction") == "score_improved"]
    if not improved:
        return ""

    headers = "| Company | Prev Score | New Score | Delta | Tier | Contact | Role |"
    separator = "|---|---|---|---|---|---|---|"
    rows = []
    for lead in improved:
        rows.append(
            f"| {lead.get('company_name', '')} "
            f"| {lead.get('previous_score', '—')} "
            f"| {lead.get('final_score', '')} "
            f"| {lead.get('score_delta', '—')} "
            f"| {lead.get('tier', '')} "
            f"| {lead.get('contact_name', '')} "
            f"| {lead.get('contact_role', '')} |"
        )

    table = "\n".join([headers, separator] + rows)
    return f"## Score-Improved Leads\n\nThese {len(improved)} companies scored significantly higher than in their previous run.\n\n{table}\n\n---\n"
```

- [ ] **Step 9: Create sections/breakdowns.py**

```python
def render_breakdowns(summary: dict) -> str:
    by_niche = summary.get("breakdown_by_niche", {})
    by_city = summary.get("breakdown_by_city", {})

    niche_rows = "\n".join(f"| {niche} | {count} |" for niche, count in by_niche.items())
    niche_table = f"| Niche | Leads |\n|---|---|\n{niche_rows}" if niche_rows else "_No niche data._"

    city_rows = "\n".join(f"| {city} | {count} |" for city, count in by_city.items())
    city_table = f"| City | Leads |\n|---|---|\n{city_rows}" if city_rows else "_No city data._"

    return (
        f"## Breakdown by Niche\n\n{niche_table}\n\n---\n"
        f"## Breakdown by City\n\n{city_table}\n\n---\n"
    )
```

- [ ] **Step 10: Create sections/quality.py**

```python
def render_quality(summary: dict, leads: list[dict]) -> str:
    stored = summary.get("pipeline_counts", {}).get("stored", 0) or len(leads)
    email_count = summary.get("leads_with_verified_email", 0)
    cnpj_count = summary.get("leads_with_cnpj_verified", 0)
    contact_count = sum(1 for l in leads if l.get("contact_name"))
    linkedin_count = sum(1 for l in leads if l.get("linkedin_url"))
    tech_count = sum(1 for l in leads if l.get("tech_stack_detected"))

    def pct(n): return f"{round(n / stored * 100, 1)}%" if stored else "—"

    rows = [
        f"| Verified email | {email_count} | {pct(email_count)} |",
        f"| CNPJ verified | {cnpj_count} | {pct(cnpj_count)} |",
        f"| Contact found | {contact_count} | {pct(contact_count)} |",
        f"| LinkedIn URL | {linkedin_count} | {pct(linkedin_count)} |",
        f"| Tech stack data | {tech_count} | {pct(tech_count)} |",
    ]

    table = "| Metric | Count | % |\n|---|---|---|\n" + "\n".join(rows)
    return f"## Enrichment Quality\n\n{table}\n\n---\n"
```

- [ ] **Step 11: Run all section tests**

```bash
pytest tests/test_sections/ -v
```
Expected: all PASS

- [ ] **Step 12: Commit**

```bash
git add reporting-service/sections/ tests/test_sections/
git commit -m "feat(s07): add all eight report section generators"
```

---

## Task 4: FastAPI Entry Point

**Files:**
- Create: `reporting-service/main.py`
- Create: `tests/test_main.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_main.py
import json
import csv
import pytest
from pathlib import Path
from httpx import AsyncClient, ASGITransport
from main import app


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def _make_run_dir(tmp_path: Path) -> Path:
    run_dir = tmp_path / "run_001"
    run_dir.mkdir()

    summary = {
        "run_id": "run_001",
        "label": "Test",
        "completed_at": "2026-05-12T10:00:00Z",
        "pipeline_counts": {"scraped": 10, "enriched": 8, "scored": 6, "deduped": 5, "stored": 4},
        "drop_summary": {},
        "tier_distribution": {"HOT": {"count": 2, "pct": 50}, "WARM": {"count": 2, "pct": 50}, "COLD": {"count": 0, "pct": 0}},
        "score_distribution": {"min": 0.5, "max": 0.9, "mean": 0.7, "median": 0.7},
        "dedup_summary": {"new_companies": 4, "revisited_companies": 0, "score_improved": 0, "score_declined": 0, "score_stable": 0},
        "leads_with_verified_email": 3,
        "leads_with_cnpj_verified": 4,
        "breakdown_by_niche": {"fintech": 4},
        "breakdown_by_city": {"São Paulo": 4},
        "top_leads": [],
    }
    (run_dir / "summary.json").write_text(json.dumps(summary))

    leads_rows = [{"domain": "a.com", "company_name": "A", "final_score": "0.85", "tier": "HOT",
                   "contact_name": "Ana", "contact_role": "CTO", "contact_email": "ana@a.com",
                   "cnpj_verified": "True", "linkedin_url": "", "niche": "fintech",
                   "hq_city": "SP", "headcount_range": "51-100",
                   "score_direction": "", "previous_score": "", "score_delta": "",
                   "tech_stack_detected": "AWS"}]
    with (run_dir / "leads.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=leads_rows[0].keys())
        writer.writeheader()
        writer.writerows(leads_rows)

    return run_dir


@pytest.mark.asyncio
async def test_report_run_returns_202(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    run_dir = _make_run_dir(tmp_path)
    response = await client.post("/report/run", json={"run_id": "run_001"})
    assert response.status_code == 202


@pytest.mark.asyncio
async def test_report_creates_report_md(client, tmp_path, monkeypatch):
    import asyncio
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    _make_run_dir(tmp_path)
    await client.post("/report/run", json={"run_id": "run_001"})
    await asyncio.sleep(0.1)
    assert (tmp_path / "run_001" / "report.md").exists()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_main.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create main.py**

```python
import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from reader import read_summary, read_top_leads
from sections.header import render_header
from sections.funnel import render_funnel
from sections.tiers import render_tiers
from sections.top_leads import render_top_leads
from sections.improved import render_improved
from sections.breakdowns import render_breakdowns
from sections.quality import render_quality

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Reporting Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/report/run", status_code=202)
async def report_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id

    try:
        summary = read_summary(run_dir)
    except FileNotFoundError:
        logger.error("summary.json missing for run %s — cannot generate report", run_id)
        return

    leads = read_top_leads(run_dir, count=settings.top_leads_count)

    sections = [
        ("header", lambda: render_header(summary, run_dir=str(run_dir))),
        ("funnel", lambda: render_funnel(summary)),
        ("tiers", lambda: render_tiers(summary)),
        ("top_leads", lambda: render_top_leads(leads)),
        ("improved", lambda: render_improved(summary, leads)),
        ("breakdowns", lambda: render_breakdowns(summary)),
        ("quality", lambda: render_quality(summary, leads)),
    ]

    parts = []
    for name, fn in sections:
        try:
            parts.append(fn())
        except Exception as e:
            logger.warning("Section '%s' failed: %s", name, e)
            parts.append(f"\n> ⚠️ Section '{name}' failed to render: {e}\n\n---\n")

    report_md = "\n".join(parts)
    report_path = run_dir / "report.md"
    report_path.write_text(report_md, encoding="utf-8")

    stored = summary.get("pipeline_counts", {}).get("stored", 0)
    tiers = summary.get("tier_distribution", {})
    hot = tiers.get("HOT", {}).get("count", 0)
    warm = tiers.get("WARM", {}).get("count", 0)
    cold = tiers.get("COLD", {}).get("count", 0)
    top_score = summary.get("score_distribution", {}).get("max", 0)

    print(f"Report written: {report_path.absolute()}")
    print(f"{run_id} — {stored} leads stored ({hot} HOT, {warm} WARM, {cold} COLD) — top score: {top_score}")
```

- [ ] **Step 4: Run all tests**

```bash
pytest tests/ -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add reporting-service/main.py tests/test_main.py
git commit -m "feat(s07): wire FastAPI endpoint, complete reporting-service"
```

---

## Self-Review

**Spec coverage:**
- Read summary.json → `reader.read_summary`
- Read leads.csv for top leads → `reader.read_top_leads`
- Section 1 — Header (run_id, label, file paths) → `sections/header.py`
- Section 2 — Pipeline funnel with drop reasons → `sections/funnel.py`
- Section 3 — Tier distribution and score stats → `sections/tiers.py`
- Section 4 — Top N leads table → `sections/top_leads.py`
- Section 5 — Score-improved leads (omitted if none) → `sections/improved.py`
- Section 6 — Breakdown by niche → `sections/breakdowns.py`
- Section 7 — Breakdown by city → `sections/breakdowns.py`
- Section 8 — Enrichment quality → `sections/quality.py`
- Write report.md with UTF-8 → `main.py`
- Print file path and one-line summary → `main.py`
- Section failure isolation (replace with error note) → try/except in section loop
- No trigger to next service (terminal) → confirmed, no trigger.py in this service

**Placeholder scan:** None found.

**Type consistency:** All section functions take `summary: dict` and optionally `leads: list[dict]` with consistent signatures. `render_improved` takes both; `render_quality` takes both; others take `summary` only.
