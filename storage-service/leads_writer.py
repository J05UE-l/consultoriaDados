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
