# S05 Deduplication Service — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the deduplication service that checks every scored lead against a persistent cross-run registry, applies a freshness window, detects score changes on revisits, updates the registry atomically, and writes passing records to `deduped_records.jsonl`.

**Architecture:** FastAPI trigger endpoint. Registry is loaded once into memory at run start, processed in sequence, and written back atomically at the end. Primary key is normalized domain; secondary key is CNPJ for rebrand detection. No database — flat JSON file on disk only.

**Tech Stack:** Python 3.12, FastAPI, pydantic, pytest

---

## File Structure

```
dedup-service/
├── Dockerfile
├── requirements.txt
├── config.py                # Settings from env vars
├── main.py                  # FastAPI app, POST /dedup/run
├── reader.py                # Reads scored_records.jsonl
├── registry.py              # Loads, queries, updates, and saves dedup_registry.json
├── normalizer.py            # Normalizes domain to root domain
├── freshness.py             # Computes days since last_seen_at
├── delta.py                 # Computes score delta and direction
└── writer.py                # Writes deduped_records.jsonl and dropped_records.jsonl
tests/
├── test_config.py
├── test_normalizer.py
├── test_freshness.py
├── test_delta.py
├── test_registry.py
└── test_writer.py
```

---

## Task 1: Scaffolding and Config

**Files:**
- Create: `dedup-service/requirements.txt`
- Create: `dedup-service/Dockerfile`
- Create: `dedup-service/config.py`

- [ ] **Step 1: Create requirements.txt**

```
fastapi==0.111.0
uvicorn[standard]==0.29.0
pydantic==2.7.1
pydantic-settings==2.2.1
httpx==0.27.0
pytest==8.2.0
pytest-asyncio==0.23.6
```

- [ ] **Step 2: Create Dockerfile**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8004"]
```

- [ ] **Step 3: Write failing test for Settings**

```python
# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.freshness_window_days == 90
    assert s.score_delta_threshold == 0.15
    assert s.storage_service_url == "http://storage-service:8005"
```

- [ ] **Step 4: Run test to verify it fails, then create config.py**

```bash
cd dedup-service
pytest tests/test_config.py -v
```

```python
# config.py
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    output_base_path: str = "./outputs"
    freshness_window_days: int = 90
    score_delta_threshold: float = 0.15
    storage_service_url: str = "http://storage-service:8005"
    log_level: str = "INFO"

    class Config:
        env_file = ".env"

settings = Settings()
```

- [ ] **Step 5: Run test to verify it passes**

```bash
pytest tests/test_config.py -v
```
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add dedup-service/
git commit -m "feat(s05): scaffold dedup-service"
```

---

## Task 2: Domain Normalizer

**Files:**
- Create: `dedup-service/normalizer.py`
- Create: `tests/test_normalizer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_normalizer.py
from normalizer import normalize_domain


def test_strips_www():
    assert normalize_domain("www.converta.ai") == "converta.ai"

def test_strips_https():
    assert normalize_domain("https://converta.ai") == "converta.ai"

def test_strips_subdomain():
    assert normalize_domain("app.converta.ai") == "converta.ai"

def test_strips_path():
    assert normalize_domain("https://converta.ai/sobre") == "converta.ai"

def test_already_normalized():
    assert normalize_domain("converta.ai") == "converta.ai"

def test_none_returns_none():
    assert normalize_domain(None) is None

def test_empty_string_returns_none():
    assert normalize_domain("") is None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_normalizer.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create normalizer.py**

```python
from typing import Optional
from urllib.parse import urlparse


def normalize_domain(domain: Optional[str]) -> Optional[str]:
    if not domain:
        return None

    raw = domain.strip()
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw

    parsed = urlparse(raw)
    host = parsed.hostname or ""

    parts = host.split(".")
    if len(parts) > 2:
        # Strip subdomains: keep last two parts (e.g. converta.ai)
        # For .com.br style, keep last three (e.g. acme.com.br)
        if parts[-2] in ("com", "co", "org", "net", "gov") and len(parts[-1]) == 2:
            host = ".".join(parts[-3:])
        else:
            host = ".".join(parts[-2:])

    return host or None
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_normalizer.py -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add dedup-service/normalizer.py tests/test_normalizer.py
git commit -m "feat(s05): add domain normalizer with subdomain stripping"
```

---

## Task 3: Freshness and Delta

**Files:**
- Create: `dedup-service/freshness.py`
- Create: `dedup-service/delta.py`
- Create: `tests/test_freshness.py`
- Create: `tests/test_delta.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_freshness.py
from datetime import datetime, timezone, timedelta
from freshness import is_stale


def test_record_seen_200_days_ago_is_stale():
    last_seen = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
    assert is_stale(last_seen, window_days=90) is True


def test_record_seen_10_days_ago_is_not_stale():
    last_seen = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    assert is_stale(last_seen, window_days=90) is False


def test_window_0_means_always_stale():
    last_seen = datetime.now(timezone.utc).isoformat()
    assert is_stale(last_seen, window_days=0) is True


def test_exactly_on_boundary_is_not_stale():
    last_seen = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
    assert is_stale(last_seen, window_days=90) is False
```

```python
# tests/test_delta.py
from delta import compute_delta, ScoreDirection


def test_upward_delta_above_threshold():
    result = compute_delta(previous=0.70, current=0.87, threshold=0.15)
    assert result.delta == pytest.approx(0.17, abs=1e-4)
    assert result.direction == ScoreDirection.IMPROVED


def test_downward_delta_above_threshold():
    import pytest
    result = compute_delta(previous=0.87, current=0.65, threshold=0.15)
    assert result.direction == ScoreDirection.DECLINED


def test_small_delta_is_stable():
    result = compute_delta(previous=0.70, current=0.72, threshold=0.15)
    assert result.direction == ScoreDirection.STABLE
```

- [ ] **Step 2: Add missing import to test_delta.py**

```python
# tests/test_delta.py (complete)
import pytest
from delta import compute_delta, ScoreDirection


def test_upward_delta_above_threshold():
    result = compute_delta(previous=0.70, current=0.87, threshold=0.15)
    assert result.delta == pytest.approx(0.17, abs=1e-4)
    assert result.direction == ScoreDirection.IMPROVED


def test_downward_delta_above_threshold():
    result = compute_delta(previous=0.87, current=0.65, threshold=0.15)
    assert result.direction == ScoreDirection.DECLINED


def test_small_delta_is_stable():
    result = compute_delta(previous=0.70, current=0.72, threshold=0.15)
    assert result.direction == ScoreDirection.STABLE
```

- [ ] **Step 3: Run tests to verify they fail**

```bash
pytest tests/test_freshness.py tests/test_delta.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 4: Create freshness.py**

```python
from datetime import datetime, timezone


def is_stale(last_seen_at: str, window_days: int) -> bool:
    if window_days == 0:
        return True
    last_seen = datetime.fromisoformat(last_seen_at.replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    days_since = (now - last_seen).days
    return days_since > window_days
```

- [ ] **Step 5: Create delta.py**

```python
from dataclasses import dataclass
from enum import Enum


class ScoreDirection(str, Enum):
    IMPROVED = "score_improved"
    DECLINED = "score_declined"
    STABLE = "score_stable"


@dataclass
class DeltaResult:
    delta: float
    direction: ScoreDirection


def compute_delta(previous: float, current: float, threshold: float) -> DeltaResult:
    delta = round(current - previous, 4)
    abs_delta = abs(delta)

    if abs_delta < threshold:
        return DeltaResult(delta=abs_delta, direction=ScoreDirection.STABLE)

    direction = ScoreDirection.IMPROVED if delta > 0 else ScoreDirection.DECLINED
    return DeltaResult(delta=abs_delta, direction=direction)
```

- [ ] **Step 6: Run tests**

```bash
pytest tests/test_freshness.py tests/test_delta.py -v
```
Expected: all PASS

- [ ] **Step 7: Commit**

```bash
git add dedup-service/freshness.py dedup-service/delta.py tests/
git commit -m "feat(s05): add freshness window checker and score delta detector"
```

---

## Task 4: Registry

**Files:**
- Create: `dedup-service/registry.py`
- Create: `tests/test_registry.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_registry.py
import json
import pytest
from pathlib import Path
from registry import DedupRegistry


def test_empty_registry_on_first_run(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    assert reg.lookup_domain("converta.ai") is None


def test_register_new_domain(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    reg.register("converta.ai", cnpj="12345678000199", score=0.87, tier="HOT", run_id="run_001")
    entry = reg.lookup_domain("converta.ai")
    assert entry is not None
    assert entry["last_score"] == 0.87
    assert entry["times_seen"] == 1


def test_lookup_by_cnpj_finds_existing_entry(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    reg.register("converta.ai", cnpj="12345678000199", score=0.87, tier="HOT", run_id="run_001")
    found = reg.lookup_cnpj("12345678000199")
    assert found is not None
    assert found["domain"] == "converta.ai"


def test_update_existing_entry_increments_times_seen(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    reg.register("converta.ai", cnpj=None, score=0.70, tier="WARM", run_id="run_001")
    reg.update("converta.ai", score=0.85, tier="HOT", run_id="run_002")
    entry = reg.lookup_domain("converta.ai")
    assert entry["times_seen"] == 2
    assert entry["last_score"] == 0.85


def test_save_writes_atomic_json(tmp_path):
    reg = DedupRegistry(base_path=tmp_path)
    reg.register("converta.ai", cnpj=None, score=0.80, tier="HOT", run_id="run_001")
    reg.save()
    registry_file = tmp_path / "dedup_registry.json"
    assert registry_file.exists()
    data = json.loads(registry_file.read_text())
    assert "converta.ai" in data


def test_load_reads_existing_registry(tmp_path):
    existing = {"converta.ai": {"last_score": 0.75, "last_tier": "WARM", "times_seen": 1,
                                "first_seen_at": "2026-01-01T00:00:00Z",
                                "last_seen_at": "2026-01-01T00:00:00Z",
                                "last_run_id": "run_000", "cnpj": None}}
    (tmp_path / "dedup_registry.json").write_text(json.dumps(existing))
    reg = DedupRegistry(base_path=tmp_path)
    assert reg.lookup_domain("converta.ai")["last_score"] == 0.75
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_registry.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create registry.py**

```python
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
        entry = self._data.get(domain, {})
        entry["last_seen_at"] = datetime.now(timezone.utc).isoformat()
        entry["last_score"] = score
        entry["last_tier"] = tier
        entry["last_run_id"] = run_id
        entry["times_seen"] = entry.get("times_seen", 1) + 1
        self._data[domain] = entry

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
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_registry.py -v
```
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add dedup-service/registry.py tests/test_registry.py
git commit -m "feat(s05): add dedup registry with atomic save and CNPJ secondary index"
```

---

## Task 5: Reader, Writer, Trigger, and FastAPI Entry Point

**Files:**
- Create: `dedup-service/reader.py`
- Create: `dedup-service/writer.py`
- Create: `dedup-service/trigger.py`
- Create: `dedup-service/main.py`

- [ ] **Step 1: Create reader.py**

```python
import json
from pathlib import Path
from typing import Iterator


def read_scored_records(run_dir: Path | str) -> Iterator[dict]:
    path = Path(run_dir) / "scored_records.jsonl"
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)
```

- [ ] **Step 2: Write failing tests for writer**

```python
# tests/test_writer.py
import json
from pathlib import Path
from writer import DedupWriter

SAMPLE = {"run_id": "run_001", "company": {"domain": "acme.com"}, "scoring": {"final_score": 0.85}}

def test_write_passed_appends_dedup_block(tmp_path):
    w = DedupWriter(run_dir=tmp_path)
    w.write_passed(SAMPLE, dedup_block={"status": "new", "revisit": False})
    data = json.loads((tmp_path / "deduped_records.jsonl").read_text().strip())
    assert data["dedup"]["status"] == "new"

def test_write_dropped_appends_to_dropped(tmp_path):
    w = DedupWriter(run_dir=tmp_path)
    w.write_dropped(SAMPLE, drop_reason="duplicate_recent")
    data = json.loads((tmp_path / "dropped_records.jsonl").read_text().strip())
    assert data["drop_reason"] == "duplicate_recent"
    assert data["drop_stage"] == "deduplication"
```

- [ ] **Step 3: Run test to verify it fails**

```bash
pytest tests/test_writer.py -v
```
Expected: `ModuleNotFoundError`

- [ ] **Step 4: Create writer.py**

```python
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
```

- [ ] **Step 5: Run writer tests**

```bash
pytest tests/test_writer.py -v
```
Expected: PASS

- [ ] **Step 6: Create trigger.py**

```python
import asyncio
import httpx


class TriggerError(Exception):
    pass


async def trigger_storage_service(
    run_id: str,
    url: str = "http://storage-service:8005",
    max_retries: int = 3,
) -> None:
    endpoint = f"{url}/store/run"
    delay = 1.0
    async with httpx.AsyncClient() as client:
        for attempt in range(1, max_retries + 1):
            try:
                response = await client.post(endpoint, json={"run_id": run_id}, timeout=10.0)
                if response.status_code == 202:
                    return
            except httpx.RequestError:
                pass
            if attempt < max_retries:
                await asyncio.sleep(delay)
                delay *= 2
    raise TriggerError(f"Storage service unreachable after {max_retries} attempts")
```

- [ ] **Step 7: Create main.py**

```python
import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from reader import read_scored_records
from registry import DedupRegistry
from normalizer import normalize_domain
from freshness import is_stale
from delta import compute_delta
from writer import DedupWriter
from trigger import trigger_storage_service, TriggerError

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Dedup Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/dedup/run", status_code=202)
async def dedup_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    base_path = Path(settings.output_base_path)

    registry = DedupRegistry(base_path=base_path)
    writer = DedupWriter(run_dir=run_dir)

    for record in read_scored_records(run_dir):
        domain = normalize_domain(record.get("company", {}).get("domain"))
        cnpj = record.get("cnpj_verification", {}).get("cnpj")
        score = record.get("scoring", {}).get("final_score", 0.0)
        tier = record.get("scoring", {}).get("tier", "COLD")
        now = datetime.now(timezone.utc).isoformat()

        entry = registry.lookup_domain(domain) if domain else None

        if entry is None and cnpj:
            cnpj_entry = registry.lookup_cnpj(cnpj)
            if cnpj_entry:
                entry = cnpj_entry
                if domain:
                    registry.update(cnpj_entry["domain"], score=score, tier=tier, run_id=run_id)

        if entry is None:
            if domain:
                registry.register(domain=domain, cnpj=cnpj, score=score, tier=tier, run_id=run_id)
            dedup_block = {
                "status": "new",
                "revisit": False,
                "first_seen_at": now,
                "last_seen_at": None,
                "times_seen": 1,
                "previous_score": None,
                "score_delta": None,
                "score_direction": None,
                "drop_reason": None,
            }
            writer.write_passed(record, dedup_block=dedup_block)
            continue

        stale = is_stale(entry["last_seen_at"], window_days=settings.freshness_window_days)
        if not stale:
            writer.write_dropped(record, drop_reason="duplicate_recent")
            continue

        delta_result = compute_delta(
            previous=entry["last_score"],
            current=score,
            threshold=settings.score_delta_threshold,
        )
        if domain:
            registry.update(domain=domain, score=score, tier=tier, run_id=run_id)

        dedup_block = {
            "status": "revisit",
            "revisit": True,
            "first_seen_at": entry.get("first_seen_at"),
            "last_seen_at": entry.get("last_seen_at"),
            "times_seen": entry.get("times_seen", 1) + 1,
            "previous_score": entry["last_score"],
            "score_delta": delta_result.delta,
            "score_direction": delta_result.direction.value,
            "drop_reason": None,
        }
        writer.write_passed(record, dedup_block=dedup_block)

    registry.save()

    try:
        await trigger_storage_service(run_id=run_id, url=settings.storage_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger storage service: %s", e)
```

- [ ] **Step 8: Run all tests**

```bash
pytest tests/ -v
```
Expected: all PASS

- [ ] **Step 9: Commit**

```bash
git add dedup-service/reader.py dedup-service/writer.py dedup-service/trigger.py dedup-service/main.py
git commit -m "feat(s05): wire FastAPI endpoint, complete dedup-service"
```

---

## Self-Review

**Spec coverage:**
- Read scored_records.jsonl → `reader.py`
- Load registry from dedup_registry.json → `registry.py`
- Domain normalization → `normalizer.py`
- Primary lookup by domain → `registry.lookup_domain`
- Secondary lookup by CNPJ → `registry.lookup_cnpj`
- Freshness check (90-day window) → `freshness.py`
- Score delta detection with direction → `delta.py`
- Registry update (new / revisit) → `registry.register` + `registry.update`
- Write deduped + dropped → `writer.py`
- Atomic registry save → `registry.save()` with tempfile rename
- Trigger Service 06 → `trigger.py`

**Placeholder scan:** None found.

**Type consistency:** `ScoreDirection` enum defined in delta.py with `.value` string used in dedup_block. `DedupRegistry` methods `register`, `update`, `lookup_domain`, `lookup_cnpj` have consistent signatures across test and implementation.
