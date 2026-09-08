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
