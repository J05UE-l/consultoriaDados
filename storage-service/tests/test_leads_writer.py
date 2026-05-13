import csv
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
