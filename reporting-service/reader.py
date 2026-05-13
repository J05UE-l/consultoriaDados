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
        rows = list(csv.DictReader(f))
    return sorted(rows, key=lambda r: float(r.get("final_score") or 0), reverse=True)[:count]
