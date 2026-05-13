import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))

import csv
import json
import pytest
from reader import read_summary, read_top_leads


def test_reads_summary_json(tmp_path):
    summary = {"run_id": "run_001", "tier_distribution": {"HOT": {"count": 5}}}
    (tmp_path / "summary.json").write_text(json.dumps(summary))
    result = read_summary(tmp_path)
    assert result["run_id"] == "run_001"


def test_raises_when_summary_missing(tmp_path):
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
