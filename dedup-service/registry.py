import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


class DedupRegistry:
    def __init__(self, base_path: Path | str):
        self._base_path = Path(base_path)
        self._registry_path = self._base_path / "dedup_registry.json"
        self._data: dict[str, dict] = {}
        self._cnpj_index: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if not self._registry_path.exists():
            return
        self._data = json.loads(self._registry_path.read_text(encoding="utf-8"))
        for domain, entry in self._data.items():
            if entry.get("cnpj"):
                self._cnpj_index[entry["cnpj"]] = domain

    def lookup_domain(self, domain: str) -> Optional[dict]:
        return self._data.get(domain)

    def lookup_cnpj(self, cnpj: str) -> Optional[dict]:
        domain = self._cnpj_index.get(cnpj)
        if not domain:
            return None
        entry = self._data.get(domain)
        if entry:
            return {"domain": domain, **entry}
        return None

    def register(self, domain: str, cnpj: Optional[str], score: float, tier: str, run_id: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self._data[domain] = {
            "first_seen_at": now,
            "last_seen_at": now,
            "last_run_id": run_id,
            "last_score": score,
            "last_tier": tier,
            "cnpj": cnpj,
            "times_seen": 1,
        }
        if cnpj:
            self._cnpj_index[cnpj] = domain

    def update(self, domain: str, score: float, tier: str, run_id: str) -> None:
        if domain not in self._data:
            return
        entry = self._data[domain]
        entry["last_seen_at"] = datetime.now(timezone.utc).isoformat()
        entry["last_score"] = score
        entry["last_tier"] = tier
        entry["last_run_id"] = run_id
        entry["times_seen"] = entry.get("times_seen", 1) + 1

    def save(self) -> None:
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=self._base_path, prefix=".registry_", suffix=".tmp"
        )
        try:
            with open(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
            Path(tmp_path).replace(self._registry_path)
        except Exception:
            Path(tmp_path).unlink(missing_ok=True)
            raise
