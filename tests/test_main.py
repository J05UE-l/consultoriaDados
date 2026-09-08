import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))

import json
import csv
import asyncio
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from main import app


@pytest_asyncio.fixture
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
        "tier_distribution": {
            "HOT": {"count": 2, "pct": 50},
            "WARM": {"count": 2, "pct": 50},
            "COLD": {"count": 0, "pct": 0},
        },
        "score_distribution": {"min": 0.5, "max": 0.9, "mean": 0.7, "median": 0.7},
        "dedup_summary": {
            "new_companies": 4, "revisited_companies": 0,
            "score_improved": 0, "score_declined": 0, "score_stable": 0,
        },
        "leads_with_verified_email": 3,
        "leads_with_cnpj_verified": 4,
        "breakdown_by_niche": {"fintech": 4},
        "breakdown_by_city": {"São Paulo": 4},
        "top_leads": [],
    }
    (run_dir / "summary.json").write_text(json.dumps(summary))

    leads_rows = [{
        "domain": "a.com", "company_name": "A", "final_score": "0.85", "tier": "HOT",
        "contact_name": "Ana", "contact_role": "CTO", "contact_email": "ana@a.com",
        "cnpj_verified": "True", "linkedin_url": "", "niche": "fintech",
        "hq_city": "SP", "headcount_range": "51-100",
        "score_direction": "", "previous_score": "", "score_delta": "",
        "tech_stack_detected": "AWS",
    }]
    with (run_dir / "leads.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=leads_rows[0].keys())
        writer.writeheader()
        writer.writerows(leads_rows)

    return run_dir


@pytest.mark.asyncio
async def test_report_run_returns_202(client, tmp_path, monkeypatch):
    import main as m
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    _make_run_dir(tmp_path)
    response = await client.post("/report/run", json={"run_id": "run_001"})
    assert response.status_code == 202


@pytest.mark.asyncio
async def test_report_creates_report_md(client, tmp_path, monkeypatch):
    import main as m
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    _make_run_dir(tmp_path)
    await client.post("/report/run", json={"run_id": "run_001"})
    await asyncio.sleep(0.1)
    assert (tmp_path / "run_001" / "report.md").exists()
