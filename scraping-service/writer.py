import json
from pathlib import Path
from models import RawRecord


class RecordWriter:
    def __init__(self, run_dir: Path | str):
        self._run_dir = Path(run_dir)
        self._raw_path = self._run_dir / "raw_records.jsonl"
        self._dropped_path = self._run_dir / "dropped_records.jsonl"

    def write_passed(self, record: RawRecord) -> None:
        self._append(self._raw_path, record.model_dump(mode="json"))

    def write_dropped(self, record: RawRecord, drop_reason: str) -> None:
        data = record.model_dump(mode="json")
        data["drop_reason"] = drop_reason
        data["drop_stage"] = "scraping"
        self._append(self._dropped_path, data)

    def _append(self, path: Path, data: dict) -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")
