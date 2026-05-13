import json
from pathlib import Path


class DedupWriter:
    def __init__(self, run_dir: Path | str):
        self._run_dir = Path(run_dir)
        self._deduped_path = self._run_dir / "deduped_records.jsonl"
        self._dropped_path = self._run_dir / "dropped_records.jsonl"

    def write_passed(self, record: dict, dedup_block: dict) -> None:
        data = {**record, "dedup": dedup_block}
        self._append(self._deduped_path, data)

    def write_dropped(self, record: dict, drop_reason: str) -> None:
        data = {**record, "drop_reason": drop_reason, "drop_stage": "deduplication"}
        self._append(self._dropped_path, data)

    def _append(self, path: Path, data: dict) -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")
