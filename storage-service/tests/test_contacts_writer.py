import csv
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
