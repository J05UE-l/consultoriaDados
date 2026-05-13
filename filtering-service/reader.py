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
