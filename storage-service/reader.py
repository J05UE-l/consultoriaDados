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
