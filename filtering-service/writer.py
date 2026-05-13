import json
from datetime import datetime, timezone
from pathlib import Path


class ScoringWriter:
    def __init__(self, run_dir: Path | str):
        self._run_dir = Path(run_dir)
        self._scored_path = self._run_dir / "scored_records.jsonl"
        self._dropped_path = self._run_dir / "dropped_records.jsonl"

    def write_scored(self, record: dict) -> None:
        record["scored_at"] = datetime.now(timezone.utc).isoformat()
        self._append(self._scored_path, record)

    def write_dropped(self, record: dict, drop_reason: str) -> None:
        record["drop_reason"] = drop_reason
        record["drop_stage"] = "filtering"
        self._append(self._dropped_path, record)

    def _append(self, path: Path, data: dict) -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")
