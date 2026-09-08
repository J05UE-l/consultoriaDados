# 07 — Give the pipeline a failure surface (`run_state.json`)

**Pain rank:** 7 of 7 (largest) · **Effort:** 4–6 h focused, ~1 h per service after the first · **Risk:** medium (touches all 7 `main.py` files; zero business logic) · **Touches:** `config-service/run_state.py`, `scraping-service/run_state.py`, `enrichment-service/run_state.py`, `filtering-service/run_state.py`, `dedup-service/run_state.py`, `storage-service/run_state.py`, `reporting-service/run_state.py` (7 byte-identical copies), the matching `<svc>/tests/test_run_state.py` × 7, `<svc>/tests/test_run_state_wiring.py` × 7, and `<svc>/main.py` × 7

---

## The Issue

Every service in the chain hands work to a detached task and answers `202` before the work has happened. Verified in all seven `main.py` files:

```python
# scraping-service/main.py:38-41   (identical shape in enrichment, filtering, dedup, storage, reporting)
@app.post("/scrape/run", status_code=202)
async def scrape_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}
```

`asyncio.create_task` returns a task handle that nobody keeps, nobody awaits, and nobody adds a done-callback to. If `_run_pipeline` raises, the exception is stored on a garbage-collectable task object and surfaces — at best — as an `asyncio` "Task exception was never retrieved" line on stderr, long after the HTTP caller went away with its `202`.

The failure modes present in the code right now:

| Where | What is lost |
|---|---|
| `scraping-service/main.py:47` `config = json.loads(config_path.read_text())` | missing `run_config.json` → `FileNotFoundError` inside the orphaned task; caller already got `202` |
| `enrichment-service/main.py:44`, `filtering-service/main.py:37`, `storage-service/main.py:35` | same, same, same |
| `filtering-service/main.py:70-72` | per-record scoring failure is `logger.error` + `continue`. Records vanish from the funnel with no count anywhere |
| `scraping-service/main.py:82-84` | a whole failed adapter is `logger.error` + `continue` |
| `scraping-service/main.py:103-104`, `enrichment:92-93`, `filtering:117-118`, `dedup:103-104`, `storage:64-65` | a dead downstream service is a single `logger.error`. The chain simply stops; nothing records that it stopped |
| `reporting-service/main.py:39-41` | missing `summary.json` → `logger.error` + bare `return`. The run just ends |

Only `config-service` is honest, because its work is done inside the request (`initialize_run` → `trigger_scraping_service`) and it returns real `409` / `422` / `503` codes. Everything downstream of it is fire-and-forget.

There is no run status file and no status endpoint anywhere in the repo (`grep -rn "health\|status/" */main.py` returns nothing but the literal `"status": "accepted"` strings). Consequence: **a run that died at enrichment is indistinguishable from a run still working.** The only way to guess is to `ls outputs/{run_id}/` and infer from which files exist — which cannot distinguish "enrichment produced zero records" from "enrichment crashed on record 1".

## Why It Hurts

- **No stop condition.** The operator runs the mock pipeline, waits, and has to guess whether to keep waiting. `RUNBOOK.md` tells them to poll for files; files are a lagging, ambiguous signal.
- **No error text.** The exception message exists only in the container's stdout, interleaved across seven containers, and is gone on `docker compose down`.
- **Silent record loss.** `filtering-service` can drop every single record to scoring exceptions and still write a `summary.json` reporting a clean funnel. The `scored` count in `summary.json` is derived from `dropped_records.jsonl` drop-stage tallies (`storage-service/main.py:45-51`), and a `continue`d record is written to *neither* file — so it is invisible in the funnel arithmetic too.
- **Chain breaks look like completions.** If `filtering-service` cannot reach `dedup-service`, filtering logs one line and exits 0. `outputs/{run_id}/` has `scored_records.jsonl` and no `deduped_records.jsonl` — exactly what an in-progress run looks like.
- **Untestable failure paths.** There is no assertion any test can make about "the run failed", so no regression test can ever cover a failure.

## Before You Start

This section is Tasks 7, 8 and 9 of `docs/superpowers/plans/2026-08-20-repo-hardening.md`. Its Global Constraints bind you:

- **No business-logic changes.** Scoring weights, hard filters, dedup thresholds, tier boundaries, CSV columns and `summary.json` shape must be byte-identical before and after. The only new artefact is `run_state.json`.
- `run_state.py` is **copy-pasted verbatim** into each of the 7 services. No shared package, no `docker-compose.yml` build-context change. Every Dockerfile stays `COPY . .` (verified: all 7 do exactly that).
- Stage names are fixed and lowercase: `config`, `scraping`, `enrichment`, `filtering`, `dedup`, `storage`, `reporting`.
- Python 3.12, `pytest==8.2.0`, `pytest-asyncio==0.23.6`. Do not upgrade anything.

Ordering dependencies you must be aware of:

1. **Do Task 1 (git hygiene) first**, or your `git add <svc>` commands will sweep in `__pycache__` and `dedup-service/venv/` (3945 tracked files today).
2. **`reporting-service` has no test infrastructure at all.** `reporting-service/tests/` is an empty directory; its actual tests live in the repo-root `tests/` with a `sys.path.insert` hack (`tests/test_main.py:1-3`). Task 2 of the plan moves them and creates `reporting-service/conftest.py` + `reporting-service/pytest.ini`. If you have not done Task 2, `import run_state` inside `reporting-service/tests/` will fail with `ModuleNotFoundError`. Minimum unblock before Step 5:

   ```bash
   cd /path/to/repo
   printf 'import sys\nfrom pathlib import Path\n\nsys.path.insert(0, str(Path(__file__).parent))\n' > reporting-service/conftest.py
   printf '[pytest]\ntestpaths = tests\nasyncio_mode = auto\n' > reporting-service/pytest.ini
   ```

   Expected: `reporting-service/conftest.py` is byte-identical to `scraping-service/conftest.py`.

3. **Venv paths differ per service today.** The plan's commands say `.venv/bin/pytest`; `dedup-service` currently has a tracked `venv/` (no dot). Task 6 rebuilds them all as `.venv` with `uv venv --python 3.12`. Until then, substitute the path that exists in the service you are in. Every command below is written with `.venv/bin/pytest`.
4. **`asyncio_mode` is not uniform.** `config-service/pytest.ini` and `filtering-service/pytest.ini` set `asyncio_mode = auto`; `dedup-service/pytest.ini` does not; `scraping-service`, `enrichment-service`, `storage-service`, `reporting-service` have no `pytest.ini` at all (default = `strict`). Every async test below carries an explicit `@pytest.mark.asyncio`, which is correct under **both** modes. Do not remove it.
5. **Import paths already work in six of seven services** — don't add new conftest files:
   - `config-service/tests/conftest.py`, `filtering-service/tests/conftest.py` → `sys.path.insert(parent.parent)`
   - `scraping-service/conftest.py` → `sys.path.insert(parent)` (service root)
   - `enrichment-service/tests/__init__.py`, `dedup-service/tests/__init__.py`, `storage-service/tests/__init__.py` → pytest inserts the service root as basedir
   - `reporting-service` → see point 2.

Record the baseline before you touch anything:

```bash
cd /path/to/repo
git rev-parse --abbrev-ref HEAD
grep -c "asyncio.create_task" */main.py
ls outputs/run_mock_test/
```

Expected: six services reporting `1` for `create_task` (`config-service/main.py` reports `0` — it has no background task), and `outputs/run_mock_test/` listing `contacts.csv deduped_records.jsonl dropped_records.jsonl enriched_records.jsonl leads.csv raw_records.jsonl run_config.json scored_records.jsonl summary.json` — and **no** `run_state.json`.

---

## The run_state.json Contract

One extra file per run: `outputs/{run_id}/run_state.json`. Written only by `run_state.py`; read by the seven `GET /{svc}/status/{run_id}` endpoints and by the operator.

```json
{
  "run_id": "run_mock_test",
  "status": "running",
  "current_stage": "filtering",
  "updated_at": "2026-08-21T14:03:11.482913+00:00",
  "stages": {
    "config":     {"status": "succeeded", "started_at": "2026-08-21T14:02:40.101002+00:00", "finished_at": "2026-08-21T14:02:40.118447+00:00", "counts": {"sources": 3}, "error": null},
    "scraping":   {"status": "succeeded", "started_at": "2026-08-21T14:02:40.310881+00:00", "finished_at": "2026-08-21T14:02:58.774310+00:00", "counts": {"passed": 6, "dropped": 1}, "error": null},
    "enrichment": {"status": "succeeded", "started_at": "2026-08-21T14:02:58.901544+00:00", "finished_at": "2026-08-21T14:03:11.402188+00:00", "counts": {"enriched": 5, "dropped": 1}, "error": null},
    "filtering":  {"status": "running",   "started_at": "2026-08-21T14:03:11.482913+00:00", "finished_at": null, "counts": {}, "error": null},
    "dedup":      {"status": "pending",   "started_at": null, "finished_at": null, "counts": {}, "error": null},
    "storage":    {"status": "pending",   "started_at": null, "finished_at": null, "counts": {}, "error": null},
    "reporting":  {"status": "pending",   "started_at": null, "finished_at": null, "counts": {}, "error": null}
  }
}
```

State machine:

- **Stage status** ∈ `pending | running | succeeded | failed`. All seven start `pending` at `init_state`.
- `start_stage(stage)` → that stage becomes `running`, `started_at` stamped, `finished_at` and `error` cleared, `current_stage` set to it.
- `finish_stage(stage, counts)` → `succeeded`, `finished_at` stamped, `counts` stored, `error` cleared.
- `fail_stage(stage, error)` → `failed`, `finished_at` stamped, `error` = `str(error)`.
- **Top-level status** ∈ `running | succeeded | failed`.
  - starts `running` at `init_state`;
  - becomes `failed` the instant **any** stage fails, and `fail_stage` sets it unconditionally;
  - becomes `succeeded` **only** when the `reporting` stage — `STAGES[-1]`, the terminal stage — finishes, and only if the run is not already `failed`.
- A stage failure does **not** advance or mark the remaining stages. They stay `pending`, which is exactly the diagnostic signal: `failed` at `filtering` + three `pending` stages after it = the chain stopped there.
- A trigger failure marks the **next** stage `failed`, not the current one. The current stage genuinely succeeded; what failed is the handoff. `error` reads `"trigger failed: ..."`.
- Writes are atomic: serialize to `run_state.json.tmp` in the same directory, then `os.replace`. A reader either sees the whole previous state or the whole new one, never a half-written file.
- `_load` is self-healing: if `run_state.json` is missing or corrupt it calls `init_state` with `run_id = run_dir.name`. This is what lets you trigger `/store/run` directly against `outputs/run_mock_test/` — a folder created long before this feature existed — and still get a state file.
- `read_state` raises `FileNotFoundError` when the file is absent. The status endpoints turn that into `404`.

---

## Steps

### Step 1 — Confirm the config-service source-count attribute path

The plan (Task 7, Step 6) writes `counts={"sources": len(payload.scraping.sources)}` and explicitly tells you to verify it rather than trust it. Verify it:

```bash
cd /path/to/repo
grep -n "class Scraping\|class RunConfig" -A 8 config-service/models/config.py
```

Expected:

```
47:class Scraping(BaseModel):
48-    sources: list[str] = Field(min_length=1)
49-    max_results_per_source: int = Field(default=50, ge=1)
...
79:class RunConfig(BaseModel):
80-    run_id: str
81-    meta: Meta
82-    icp: ICP
83-    llm_context: LLMContext
84-    scraping: Scraping
85-    guardrails: Guardrails
```

`RunConfig.scraping` is a `Scraping`, and `Scraping.sources` is a `list[str]` with `min_length=1`. **`payload.scraping.sources` is real.** Use `counts={"sources": len(payload.scraping.sources)}` as written. (Had it not existed, the instruction was to pass `counts={}` — do not invent a substitute count.)

### Step 2 — Write the run_state test suite in config-service (red)

```bash
cd /path/to/repo/config-service
cat > tests/test_run_state.py <<'EOF'
import json
from pathlib import Path

import pytest

import run_state


def test_init_state_creates_file_with_all_stages_pending(tmp_path):
    run_state.init_state(tmp_path, run_id="run_x")
    state = json.loads((tmp_path / "run_state.json").read_text())
    assert state["run_id"] == "run_x"
    assert state["status"] == "running"
    assert state["current_stage"] is None
    assert set(state["stages"]) == set(run_state.STAGES)
    assert all(s["status"] == "pending" for s in state["stages"].values())


def test_start_stage_marks_running_and_sets_current(tmp_path):
    run_state.init_state(tmp_path, run_id="run_x")
    state = run_state.start_stage(tmp_path, "scraping")
    assert state["stages"]["scraping"]["status"] == "running"
    assert state["stages"]["scraping"]["started_at"] is not None
    assert state["current_stage"] == "scraping"
    assert state["status"] == "running"


def test_finish_stage_records_counts(tmp_path):
    run_state.init_state(tmp_path, run_id="run_x")
    run_state.start_stage(tmp_path, "scraping")
    state = run_state.finish_stage(tmp_path, "scraping", counts={"passed": 4, "dropped": 1})
    assert state["stages"]["scraping"]["status"] == "succeeded"
    assert state["stages"]["scraping"]["counts"] == {"passed": 4, "dropped": 1}
    assert state["stages"]["scraping"]["error"] is None
    assert state["status"] == "running"


def test_finishing_last_stage_succeeds_the_run(tmp_path):
    run_state.init_state(tmp_path, run_id="run_x")
    state = run_state.finish_stage(tmp_path, "reporting")
    assert state["status"] == "succeeded"


def test_fail_stage_fails_the_run_and_keeps_the_message(tmp_path):
    run_state.init_state(tmp_path, run_id="run_x")
    run_state.start_stage(tmp_path, "filtering")
    state = run_state.fail_stage(tmp_path, "filtering", RuntimeError("llm down"))
    assert state["stages"]["filtering"]["status"] == "failed"
    assert "llm down" in state["stages"]["filtering"]["error"]
    assert state["status"] == "failed"
    assert state["stages"]["filtering"]["finished_at"] is not None


def test_unknown_stage_rejected(tmp_path):
    run_state.init_state(tmp_path, run_id="run_x")
    with pytest.raises(ValueError):
        run_state.start_stage(tmp_path, "nonsense")


def test_calls_self_heal_when_state_file_is_missing(tmp_path):
    # a service triggered on a run folder created before this feature existed
    state = run_state.start_stage(tmp_path, "storage")
    assert state["run_id"] == tmp_path.name
    assert state["stages"]["storage"]["status"] == "running"


def test_read_state_raises_when_absent(tmp_path):
    with pytest.raises(FileNotFoundError):
        run_state.read_state(tmp_path)


def test_write_is_atomic_no_tmp_left_behind(tmp_path):
    run_state.init_state(tmp_path, run_id="run_x")
    run_state.start_stage(tmp_path, "config")
    leftovers = [p.name for p in Path(tmp_path).iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_failed_run_stays_failed_when_a_later_stage_succeeds(tmp_path):
    run_state.init_state(tmp_path, run_id="run_x")
    run_state.fail_stage(tmp_path, "enrichment", "boom")
    state = run_state.finish_stage(tmp_path, "reporting")
    assert state["status"] == "failed"
    assert state["stages"]["enrichment"]["status"] == "failed"
    assert state["stages"]["reporting"]["status"] == "succeeded"
EOF
.venv/bin/pytest tests/test_run_state.py -q
```

Expected: a collection error, `ModuleNotFoundError: No module named 'run_state'`, exit code 2. Ten tests are defined — the plan's nine plus the "failed run stays failed" case, which pins the one behaviour the plan describes in prose but never asserts.

### Step 3 — Write run_state.py in config-service (green)

```bash
cd /path/to/repo/config-service
cat > run_state.py <<'EOF'
"""Run state tracking. Copied verbatim into every service — keep all copies identical."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

STAGES = ("config", "scraping", "enrichment", "filtering", "dedup", "storage", "reporting")

FILENAME = "run_state.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _path(run_dir) -> Path:
    return Path(run_dir) / FILENAME


def _blank_stage() -> dict:
    return {"status": "pending", "started_at": None, "finished_at": None, "counts": {}, "error": None}


def _commit(run_dir, state: dict) -> dict:
    state["updated_at"] = _now()
    path = _path(run_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return state


def read_state(run_dir) -> dict:
    return json.loads(_path(run_dir).read_text(encoding="utf-8"))


def init_state(run_dir, run_id: str) -> dict:
    state = {
        "run_id": run_id,
        "status": "running",
        "current_stage": None,
        "updated_at": _now(),
        "stages": {stage: _blank_stage() for stage in STAGES},
    }
    return _commit(run_dir, state)


def _load(run_dir) -> dict:
    try:
        state = read_state(run_dir)
    except (FileNotFoundError, NotADirectoryError, json.JSONDecodeError):
        return init_state(run_dir, run_id=Path(run_dir).name)
    state.setdefault("stages", {})
    for stage in STAGES:
        state["stages"].setdefault(stage, _blank_stage())
    return state


def _stage(state: dict, stage: str) -> dict:
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage!r} (expected one of {', '.join(STAGES)})")
    return state["stages"][stage]


def start_stage(run_dir, stage: str) -> dict:
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage!r} (expected one of {', '.join(STAGES)})")
    state = _load(run_dir)
    _stage(state, stage).update(status="running", started_at=_now(), finished_at=None, error=None)
    state["current_stage"] = stage
    if state.get("status") != "failed":
        state["status"] = "running"
    return _commit(run_dir, state)


def finish_stage(run_dir, stage: str, counts: dict | None = None) -> dict:
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage!r} (expected one of {', '.join(STAGES)})")
    state = _load(run_dir)
    _stage(state, stage).update(
        status="succeeded", finished_at=_now(), counts=counts or {}, error=None
    )
    if stage == STAGES[-1] and state.get("status") != "failed":
        state["status"] = "succeeded"
    return _commit(run_dir, state)


def fail_stage(run_dir, stage: str, error: object) -> dict:
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage!r} (expected one of {', '.join(STAGES)})")
    state = _load(run_dir)
    _stage(state, stage).update(status="failed", finished_at=_now(), error=str(error))
    state["status"] = "failed"
    return _commit(run_dir, state)
EOF
.venv/bin/pytest tests/test_run_state.py -q
```

Expected: `10 passed`.

Three deliberate deviations from the plan's listing of this module — keep them:

1. **The stage name is validated before `_load`.** In the plan, `start_stage(run_dir, "nonsense")` calls `_load` first, which — on a run folder with no state file — *writes a fresh `run_state.json` as a side effect* and only then raises `ValueError`. A rejected call must not create a state file. The guard is duplicated at the top of `start_stage`, `finish_stage` and `fail_stage`; `_stage` keeps its own check so the invariant holds even if a future caller bypasses the public functions.
2. **`_load` also catches `NotADirectoryError`.** `Path("outputs/somefile.txt/run_state.json").read_text()` raises `NotADirectoryError`, not `FileNotFoundError`, on Linux. Without this, a status call against a run\_id that collides with a file name raises a 500 instead of self-healing.
3. **`state.setdefault("stages", {})` is split from the loop.** The plan writes `state.setdefault("stages", {}).setdefault(stage, _blank_stage())` inside the loop — correct, but it re-does the outer `setdefault` seven times per call and reads as if it might not attach. Same behaviour, clearer.

Everything else — the `STAGES` tuple, the function signatures, the file shape, the `os.replace` atomicity, the `STAGES[-1]` terminal rule — is the plan's code unchanged.

### Step 4 — Wire config-service

`config-service` is the odd one out: it has **no** `asyncio.create_task` and no `_run_pipeline`. Its work happens inside the request handler, so it already reports failure by HTTP status code. What it must add is `init_state` (it is the service that creates the run folder), its own stage, and the status route.

Note: the plan says "add the status endpoint after the `/health` route". **No service in this repo has a `/health` route** — `grep -rn health */main.py` is empty. `/health` is added by Task 4 of the plan (compose healthchecks). Put the status route after `config_run` and let Task 4 slot `/health` in wherever it likes.

Failing test first — this matches the repo's existing config-service idiom (`client` fixture from `tests/conftest.py`, `respx` for the trigger, `monkeypatch.setenv` because `get_settings()` constructs a fresh `Settings()` per request):

```bash
cd /path/to/repo/config-service
cat > tests/test_run_state_wiring.py <<'EOF'
import httpx
import pytest
import respx

import run_state
from tests.test_models import VALID_PAYLOAD


@respx.mock
@pytest.mark.asyncio
async def test_config_run_writes_run_state(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(202)
    )
    response = await client.post("/config/run", json=VALID_PAYLOAD)
    assert response.status_code == 202

    state = run_state.read_state(tmp_path / "run_001")
    assert state["stages"]["config"]["status"] == "succeeded"
    assert state["stages"]["config"]["counts"] == {"sources": 2}
    assert state["current_stage"] == "config"
    assert state["status"] == "running"


@respx.mock
@pytest.mark.asyncio
async def test_config_run_marks_scraping_failed_when_trigger_dies(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    monkeypatch.setenv("TRIGGER_RETRY_COUNT", "1")
    respx.post("http://scraping-service:8001/scrape/run").mock(
        return_value=httpx.Response(503)
    )
    response = await client.post("/config/run", json=VALID_PAYLOAD)
    assert response.status_code == 503

    state = run_state.read_state(tmp_path / "run_001")
    assert state["stages"]["config"]["status"] == "succeeded"
    assert state["stages"]["scraping"]["status"] == "failed"
    assert "trigger failed" in state["stages"]["scraping"]["error"]
    assert state["status"] == "failed"


@pytest.mark.asyncio
async def test_status_endpoint_returns_state_and_404s_when_absent(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_BASE_PATH", str(tmp_path))
    run_state.init_state(tmp_path / "run_abc", run_id="run_abc")

    ok = await client.get("/config/status/run_abc")
    missing = await client.get("/config/status/nope")

    assert ok.status_code == 200
    assert ok.json()["run_id"] == "run_abc"
    assert ok.json()["stages"]["config"]["status"] == "pending"
    assert missing.status_code == 404
    assert "nope" in missing.json()["detail"]
EOF
.venv/bin/pytest tests/test_run_state_wiring.py -q
```

Expected: 3 failed — the first two with `FileNotFoundError: .../run_001/run_state.json`, the third with `assert 404 == 200` (the route does not exist yet, so FastAPI answers 404 for the *wrong* reason and the `detail` assertion fails on `"Not Found"`).

`VALID_PAYLOAD` has `"run_id": "run_001"` and `"sources": ["linkedin", "crunchbase"]`, hence `{"sources": 2}`. `TRIGGER_RETRY_COUNT=1` keeps the retry back-off (`asyncio.sleep(1)` then `2`) out of the test — with the default `3` this test would take 3 seconds.

Now the edit. `config-service/main.py` before, lines 1–45 in full:

```python
import logging
from fastapi import FastAPI, Depends
from fastapi.responses import JSONResponse
from pydantic import ValidationError as PydanticValidationError

from config import Settings
from models.config import RunConfig
from models.validators import validate_business_rules, ValidationError as BizValidationError
from initializer import initialize_run, RunAlreadyExistsError
from trigger import trigger_scraping_service, TriggerError


def get_settings() -> Settings:
    return Settings()


app = FastAPI(title="Config Service")


@app.post("/config/run", status_code=202)
async def config_run(payload: RunConfig, settings: Settings = Depends(get_settings)):
    logging.basicConfig(level=settings.log_level)
    logger = logging.getLogger(__name__)

    try:
        validate_business_rules(payload)
    except BizValidationError as e:
        return JSONResponse(status_code=422, content={"detail": str(e)})

    try:
        initialize_run(payload, base_path=settings.output_base_path)
    except RunAlreadyExistsError as e:
        return JSONResponse(status_code=409, content={"detail": str(e)})

    try:
        await trigger_scraping_service(
            run_id=payload.run_id,
            url=settings.scraping_service_url,
            max_retries=settings.trigger_retry_count,
        )
    except TriggerError as e:
        return JSONResponse(status_code=503, content={"detail": str(e)})

    logger.info("Run %s initialized and scraping service triggered", payload.run_id)
    return {"run_id": payload.run_id, "status": "accepted"}
```

After:

```diff
--- a/config-service/main.py
+++ b/config-service/main.py
@@
 import logging
+from pathlib import Path
+
 from fastapi import FastAPI, Depends
 from fastapi.responses import JSONResponse
 from pydantic import ValidationError as PydanticValidationError
 
+import run_state
 from config import Settings
 from models.config import RunConfig
 from models.validators import validate_business_rules, ValidationError as BizValidationError
 from initializer import initialize_run, RunAlreadyExistsError
 from trigger import trigger_scraping_service, TriggerError
@@
     try:
         initialize_run(payload, base_path=settings.output_base_path)
     except RunAlreadyExistsError as e:
         return JSONResponse(status_code=409, content={"detail": str(e)})
 
+    run_dir = Path(settings.output_base_path) / payload.run_id
+    run_state.init_state(run_dir, run_id=payload.run_id)
+    run_state.start_stage(run_dir, "config")
+    run_state.finish_stage(run_dir, "config", counts={"sources": len(payload.scraping.sources)})
+
     try:
         await trigger_scraping_service(
             run_id=payload.run_id,
             url=settings.scraping_service_url,
             max_retries=settings.trigger_retry_count,
         )
     except TriggerError as e:
+        run_state.fail_stage(run_dir, "scraping", f"trigger failed: {e}")
         return JSONResponse(status_code=503, content={"detail": str(e)})
 
     logger.info("Run %s initialized and scraping service triggered", payload.run_id)
     return {"run_id": payload.run_id, "status": "accepted"}
+
+
+@app.get("/config/status/{run_id}")
+async def config_status(run_id: str, settings: Settings = Depends(get_settings)):
+    run_dir = Path(settings.output_base_path) / run_id
+    try:
+        return run_state.read_state(run_dir)
+    except FileNotFoundError:
+        return JSONResponse(status_code=404, content={"detail": f"no state for run {run_id}"})
```

`init_state` must come **after** `initialize_run`, never before: `initialize_run` raises `RunAlreadyExistsError` if the folder already exists (`config-service/initializer.py:15-16`), and writing `run_state.json` first would create the folder and turn every run into a 409.

```bash
cd /path/to/repo/config-service && .venv/bin/pytest -q
```

Expected: the full suite green — the 4 pre-existing `test_main.py` tests plus the 10 `test_run_state.py` and 3 `test_run_state_wiring.py` tests. No pre-existing test may change.

### Step 5 — Fan the module and its tests out to the other six services

```bash
cd /path/to/repo
for svc in scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  cp config-service/run_state.py "$svc/run_state.py"
  mkdir -p "$svc/tests"
  cp config-service/tests/test_run_state.py "$svc/tests/test_run_state.py"
done
md5sum */run_state.py | awk '{print $1}' | sort -u | wc -l   # expect 1
```

Expected: `1`. Then confirm each copy passes unchanged in its own service:

```bash
cd /path/to/repo
for svc in scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  echo "=== $svc"; (cd "$svc" && .venv/bin/pytest tests/test_run_state.py -q | tail -1)
done
```

Expected: `10 passed` six times. `run_state.py` imports only `json`, `os`, `datetime` and `pathlib`, so it needs nothing beyond the stdlib and works in every service regardless of its `requirements.txt`.

If any of the six reports `ModuleNotFoundError: No module named 'run_state'`, its import path is broken — see "Before You Start" point 5; do not paper over it with a `sys.path` line inside the test file.

---

#### The refactor pattern (read once, apply six times)

Five services get the same mechanical transformation. **Read this before Step 6.**

Today, `_run_pipeline` is one long function: read config → do the work → trigger the next service. After the change it is two functions:

- a **helper** that is the *unchanged* old body minus the trailing trigger block, returning a counts dict;
- `_run_pipeline`, a thin state-tracking shell that owns `start_stage` / `fail_stage` / `finish_stage` and the trigger.

```python
async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    run_state.start_stage(run_dir, "<stage>")
    try:
        counts = await _<helper>(run_id, run_dir)
    except Exception as e:
        logger.exception("<Stage> failed for run %s", run_id)
        run_state.fail_stage(run_dir, "<stage>", e)
        return
    run_state.finish_stage(run_dir, "<stage>", counts=counts)

    try:
        await trigger_<next>_service(run_id=run_id, url=settings.<next>_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger <next> service: %s", e)
        run_state.fail_stage(run_dir, "<next-stage>", f"trigger failed: {e}")
```

Four properties of that shell that are not negotiable:

- `except Exception`, not `except SomeSpecificError`. The whole point is that *anything* the stage raises must land in the state file. `BaseException` is deliberately excluded so `CancelledError` on shutdown is not recorded as a business failure.
- `logger.exception` keeps the existing traceback on stdout. State file **and** log, not state file **instead of** log.
- `return` after `fail_stage` — a failed stage never triggers the next service. That was already the effect (the exception aborted the function); it is now explicit.
- the trigger's `except` keeps its existing `logger.error` line verbatim and marks the **next** stage failed, not the current one.

**HARD CONSTRAINT — repeat this to yourself at every service:** moving the body into the helper must not change one line of pipeline logic. The only permitted additions inside the helper are the counter variables, the `+= 1` statements next to the existing `writer.*` calls, and the `return`. No reordering, no early returns, no new `try`, no renamed locals, no reformatting, no "while I'm here" cleanups. If your diff of the helper against the old body shows anything other than counters and a `return`, undo it.

The guard for that constraint (run it in Step 12, and any time you are unsure):

```bash
cd /path/to/repo
git diff --stat develop -- '*/scoring/*' '*/hard_filter.py' '*/summarizer.py' '*/flattener.py' '*/registry.py'
```

Expected: **empty output.** Those five paths are the scoring engine (`filtering-service/scoring/`), the hard filters (`filtering-service/hard_filter.py`), the summary builder (`storage-service/summarizer.py`), the CSV flattener (`storage-service/flattener.py`) and the dedup registry (`dedup-service/registry.py`) — the business logic. If any line shows up, revert it.

The second half of the constraint: **the existing per-service test suites must still pass, untouched.** Do not edit, delete, skip or "adapt" a single pre-existing test to make the refactor fit. A pre-existing test that breaks is proof the body move changed behaviour — fix the code, not the test.

Per-service specifics:

| Service | Stage | Helper | Counts keys | Status route | Downstream stage on trigger failure |
|---|---|---|---|---|---|
| `config-service` | `config` | — (inline in `config_run`; no background task) | `sources` | `GET /config/status/{run_id}` | `scraping` |
| `scraping-service` | `scraping` | `_scrape` | `passed`, `dropped` | `GET /scrape/status/{run_id}` | `enrichment` |
| `enrichment-service` | `enrichment` | `_enrich` | `enriched`, `dropped` | `GET /enrich/status/{run_id}` | `filtering` |
| `filtering-service` | `filtering` | `_filter` | `scored`, `dropped`, `errors` | `GET /filter/status/{run_id}` | `dedup` |
| `dedup-service` | `dedup` | `_dedup` | `passed`, `dropped` | `GET /dedup/status/{run_id}` | `storage` |
| `storage-service` | `storage` | `_store` | `stored`, `dropped` | `GET /store/status/{run_id}` | `reporting` |
| `reporting-service` | `reporting` | — (in-place variant, see Step 11) | `failed_sections` | `GET /report/status/{run_id}` | — (terminal) |

Every status route is byte-identical apart from its path prefix:

```python
@app.get("/<prefix>/status/{run_id}")
async def <prefix>_status(run_id: str):
    run_dir = Path(settings.output_base_path) / run_id
    try:
        return run_state.read_state(run_dir)
    except FileNotFoundError:
        return JSONResponse(status_code=404, content={"detail": f"no state for run {run_id}"})
```

and each of the six needs `from fastapi.responses import JSONResponse` added to its imports (none of them import it today; `config-service` already does).

---

### Step 6 — Refactor scraping-service

Failing test first:

```bash
cd /path/to/repo/scraping-service
cat > tests/test_run_state_wiring.py <<'EOF'
import pytest
from httpx import ASGITransport, AsyncClient

import main as m
import run_state


@pytest.mark.asyncio
async def test_pipeline_marks_stage_failed_when_config_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_broken"
    run_dir.mkdir()
    # no run_config.json on purpose — _run_pipeline must record the failure, not vanish
    await m._run_pipeline("run_broken")

    state = run_state.read_state(run_dir)
    assert state["stages"]["scraping"]["status"] == "failed"
    assert state["status"] == "failed"
    assert "run_config.json" in state["stages"]["scraping"]["error"]
    assert state["stages"]["enrichment"]["status"] == "pending"


@pytest.mark.asyncio
async def test_status_endpoint_returns_state_and_404s_when_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_state.init_state(tmp_path / "run_abc", run_id="run_abc")

    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.get("/scrape/status/run_abc")
        missing = await client.get("/scrape/status/nope")

    assert ok.status_code == 200
    assert ok.json()["run_id"] == "run_abc"
    assert missing.status_code == 404
    assert "nope" in missing.json()["detail"]
EOF
.venv/bin/pytest tests/test_run_state_wiring.py -q
```

Expected: 2 failed. The first raises `FileNotFoundError: [Errno 2] No such file or directory: '.../run_broken/run_config.json'` straight out of `await m._run_pipeline(...)` — which is precisely the bug: today that exception disappears into an orphaned task instead of failing anything. The second asserts `404 == 200` on a route that does not exist.

`monkeypatch.setattr(m.settings, "output_base_path", ...)` is the idiom the repo already uses for module-level settings objects (`tests/test_main.py:67` in the current reporting tests). `scraping-service` has no `pytest.ini`, so `asyncio_mode` is `strict` and the `@pytest.mark.asyncio` markers are load-bearing.

Now the code. `scraping-service/main.py` **before**, lines 38–105:

```python
@app.post("/scrape/run", status_code=202)
async def scrape_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config_path = run_dir / "run_config.json"
    config = json.loads(config_path.read_text())

    writer = RecordWriter(run_dir=run_dir)
    system_prompt = _build_system_prompt(config)
    sources = config["scraping"]["sources"]

    if settings.llm_provider == "ollama":
        base_url = f"http://{settings.ollama_host}:{settings.ollama_port}"
        model = settings.ollama_model
    else:
        base_url = settings.llm_base_url or None
        model = settings.llm_model

    client = LLMClient(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        base_url=base_url,
        model=model,
    )
    agent = LLMAgent(client=client, system_prompt=system_prompt)

    async with BrowserSession(
        obscura_host=settings.obscura_host,
        obscura_port=settings.obscura_port,
    ) as session:
        tasks = [
            _ADAPTER_MAP[src](config=config, agent=agent, session=session).run()
            for src in sources
            if src in _ADAPTER_MAP
        ]
        all_results = await asyncio.gather(*tasks, return_exceptions=True)

    scraped_at = datetime.now(timezone.utc).isoformat()

    for source, results in zip(sources, all_results):
        if isinstance(results, Exception):
            logger.error("Adapter %s failed: %s", source, results)
            continue
        for raw in results:
            confidence = raw.pop("_confidence", 0.5)
            record = normalize_record(
                raw=raw,
                source=source,
                run_id=run_id,
                scraped_at=scraped_at,
                confidence_score=confidence,
            )
            guardrail_result = apply_guardrails(record, config["guardrails"])
            if guardrail_result.passed:
                record.warnings.extend(guardrail_result.warnings)
                writer.write_passed(record)
            else:
                writer.write_dropped(record, drop_reason=guardrail_result.drop_reason)

    try:
        await trigger_enrichment_service(run_id=run_id, url=settings.enrichment_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger enrichment service: %s", e)
```

**After** — `scrape_run` is untouched; `_run_pipeline` becomes the shell; the old body becomes `_scrape`:

```python
@app.post("/scrape/run", status_code=202)
async def scrape_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


@app.get("/scrape/status/{run_id}")
async def scrape_status(run_id: str):
    run_dir = Path(settings.output_base_path) / run_id
    try:
        return run_state.read_state(run_dir)
    except FileNotFoundError:
        return JSONResponse(status_code=404, content={"detail": f"no state for run {run_id}"})


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    run_state.start_stage(run_dir, "scraping")
    try:
        counts = await _scrape(run_id, run_dir)
    except Exception as e:
        logger.exception("Scraping failed for run %s", run_id)
        run_state.fail_stage(run_dir, "scraping", e)
        return
    run_state.finish_stage(run_dir, "scraping", counts=counts)

    try:
        await trigger_enrichment_service(run_id=run_id, url=settings.enrichment_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger enrichment service: %s", e)
        run_state.fail_stage(run_dir, "enrichment", f"trigger failed: {e}")


async def _scrape(run_id: str, run_dir: Path) -> dict:
    config_path = run_dir / "run_config.json"
    config = json.loads(config_path.read_text())

    writer = RecordWriter(run_dir=run_dir)
    system_prompt = _build_system_prompt(config)
    sources = config["scraping"]["sources"]

    if settings.llm_provider == "ollama":
        base_url = f"http://{settings.ollama_host}:{settings.ollama_port}"
        model = settings.ollama_model
    else:
        base_url = settings.llm_base_url or None
        model = settings.llm_model

    client = LLMClient(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        base_url=base_url,
        model=model,
    )
    agent = LLMAgent(client=client, system_prompt=system_prompt)

    async with BrowserSession(
        obscura_host=settings.obscura_host,
        obscura_port=settings.obscura_port,
    ) as session:
        tasks = [
            _ADAPTER_MAP[src](config=config, agent=agent, session=session).run()
            for src in sources
            if src in _ADAPTER_MAP
        ]
        all_results = await asyncio.gather(*tasks, return_exceptions=True)

    scraped_at = datetime.now(timezone.utc).isoformat()

    passed = 0
    dropped = 0
    for source, results in zip(sources, all_results):
        if isinstance(results, Exception):
            logger.error("Adapter %s failed: %s", source, results)
            continue
        for raw in results:
            confidence = raw.pop("_confidence", 0.5)
            record = normalize_record(
                raw=raw,
                source=source,
                run_id=run_id,
                scraped_at=scraped_at,
                confidence_score=confidence,
            )
            guardrail_result = apply_guardrails(record, config["guardrails"])
            if guardrail_result.passed:
                record.warnings.extend(guardrail_result.warnings)
                writer.write_passed(record)
                passed += 1
            else:
                writer.write_dropped(record, drop_reason=guardrail_result.drop_reason)
                dropped += 1

    return {"passed": passed, "dropped": dropped}
```

Diff of `_scrape` against the old body: `passed = 0`, `dropped = 0`, `passed += 1`, `dropped += 1`, `return {...}`, and the signature line. Five added lines plus the `def`. That is the entire permitted change. Note the `run_dir = Path(...)` line moved *out* of the body into the shell and arrives as a parameter — the value is identical.

Imports to add at the top of `scraping-service/main.py`:

```diff
 from fastapi import FastAPI
+from fastapi.responses import JSONResponse
 from pydantic import BaseModel
 
+import run_state
 from config import settings
```

```bash
cd /path/to/repo/scraping-service && .venv/bin/pytest -q
```

Expected: full suite green, including the 2 new wiring tests and 10 `test_run_state.py` tests. The 8 pre-existing test files must be untouched and still pass.

### Step 7 — Refactor enrichment-service

Failing test:

```bash
cd /path/to/repo/enrichment-service
cat > tests/test_run_state_wiring.py <<'EOF'
import pytest
from httpx import ASGITransport, AsyncClient

import main as m
import run_state


@pytest.mark.asyncio
async def test_pipeline_marks_stage_failed_when_config_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_broken"
    run_dir.mkdir()
    await m._run_pipeline("run_broken")

    state = run_state.read_state(run_dir)
    assert state["stages"]["enrichment"]["status"] == "failed"
    assert state["status"] == "failed"
    assert "run_config.json" in state["stages"]["enrichment"]["error"]
    assert state["stages"]["filtering"]["status"] == "pending"


@pytest.mark.asyncio
async def test_status_endpoint_returns_state_and_404s_when_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_state.init_state(tmp_path / "run_abc", run_id="run_abc")

    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.get("/enrich/status/run_abc")
        missing = await client.get("/enrich/status/nope")

    assert ok.status_code == 200
    assert ok.json()["run_id"] == "run_abc"
    assert missing.status_code == 404
EOF
.venv/bin/pytest tests/test_run_state_wiring.py -q
```

Expected: 2 failed (`FileNotFoundError` on `run_config.json`, then `404 == 200`).

Shell and status route:

```python
@app.get("/enrich/status/{run_id}")
async def enrich_status(run_id: str):
    run_dir = Path(settings.output_base_path) / run_id
    try:
        return run_state.read_state(run_dir)
    except FileNotFoundError:
        return JSONResponse(status_code=404, content={"detail": f"no state for run {run_id}"})


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    run_state.start_stage(run_dir, "enrichment")
    try:
        counts = await _enrich(run_id, run_dir)
    except Exception as e:
        logger.exception("Enrichment failed for run %s", run_id)
        run_state.fail_stage(run_dir, "enrichment", e)
        return
    run_state.finish_stage(run_dir, "enrichment", counts=counts)

    try:
        await trigger_filtering_service(run_id=run_id, url=settings.filtering_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger filtering service: %s", e)
        run_state.fail_stage(run_dir, "filtering", f"trigger failed: {e}")
```

`_enrich` is the old `_run_pipeline` body (current lines 44–88) with signature `async def _enrich(run_id: str, run_dir: Path) -> dict:` and these counters only — note `write_enriched` is called from **two** places, the timeout path and the success path, and both count:

```diff
     postings_job = JobPostingsJob(gupy_client=gupy)
 
+    enriched = 0
+    dropped = 0
     for record in read_raw_records(run_dir):
@@
         except asyncio.TimeoutError:
             logger.warning("Enrichment timeout for %s", record.get("company", {}).get("domain"))
             writer.write_enriched(record)
+            enriched += 1
             continue
@@
         drop_reason = check_disqualifiers(jobs)
         if drop_reason:
             writer.write_dropped(record, drop_reason=drop_reason)
+            dropped += 1
             continue
 
         merged = merge_results(record, jobs)
         merged["confidence_score"] = update_confidence_score(merged, jobs)
         writer.write_enriched(merged)
+        enriched += 1
+
+    return {"enriched": enriched, "dropped": dropped}
```

Imports: add `from fastapi.responses import JSONResponse` and `import run_state`.

```bash
cd /path/to/repo/enrichment-service && .venv/bin/pytest -q
```

Expected: full suite green. `tests/test_main.py` (which only asserts `/enrich/run` is registered) still passes.

### Step 8 — Refactor filtering-service

Failing test — same shape, plus one assertion specifically for the swallowed-scoring-error count:

```bash
cd /path/to/repo/filtering-service
cat > tests/test_run_state_wiring.py <<'EOF'
import json

import pytest
from httpx import ASGITransport, AsyncClient

import main as m
import run_state


@pytest.mark.asyncio
async def test_pipeline_marks_stage_failed_when_config_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_broken"
    run_dir.mkdir()
    await m._run_pipeline("run_broken")

    state = run_state.read_state(run_dir)
    assert state["stages"]["filtering"]["status"] == "failed"
    assert state["status"] == "failed"
    assert "run_config.json" in state["stages"]["filtering"]["error"]
    assert state["stages"]["dedup"]["status"] == "pending"


@pytest.mark.asyncio
async def test_status_endpoint_returns_state_and_404s_when_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_state.init_state(tmp_path / "run_abc", run_id="run_abc")

    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.get("/filter/status/run_abc")
        missing = await client.get("/filter/status/nope")

    assert ok.status_code == 200
    assert ok.json()["run_id"] == "run_abc"
    assert missing.status_code == 404
EOF
.venv/bin/pytest tests/test_run_state_wiring.py -q
```

Expected: 2 failed.

Shell — identical to the pattern, stage `filtering`, helper `_filter`, downstream `dedup`, plus the status route at `/filter/status/{run_id}`.

The counters. `filtering-service/main.py:66-72` today is:

```python
        try:
            scoring_result = await compute_final_score(
                record, icp, weights, client
            )
        except Exception as e:
            logger.error("Scoring failed for record: %s", e)
            continue
```

That `continue` is the single worst hole in the pipeline: the record is written to neither `scored_records.jsonl` nor `dropped_records.jsonl`, so it is absent from every downstream count. **Leave the behaviour exactly as it is** — do not turn it into a drop, do not re-raise. Just count it:

```diff
     writer = ScoringWriter(run_dir=run_dir)
 
+    scored = 0
+    dropped = 0
+    errors = 0
     for record in read_enriched_records(run_dir):
         filter_result = apply_hard_filters(
             record, hard_filters, strict=settings.headcount_overlap_strict
         )
         if not filter_result.passed:
             writer.write_dropped(record, drop_reason=filter_result.reason)
+            dropped += 1
             continue
 
         try:
             scoring_result = await compute_final_score(
                 record, icp, weights, client
             )
         except Exception as e:
             logger.error("Scoring failed for record: %s", e)
+            errors += 1
             continue
 
         tier = classify_tier(scoring_result.final_score)
         if tier is None:
             writer.write_dropped(record, drop_reason="score_below_threshold")
+            dropped += 1
             continue
@@
         writer.write_scored(record)
+        scored += 1
+
+    return {"scored": scored, "dropped": dropped, "errors": errors}
```

`errors > 0` in `run_state.json` is the first time in this repo's history that a swallowed scoring failure is visible anywhere but a log line.

The 30-line `dims_dict` literal (lines 80–112) moves verbatim into `_filter`. Every weight key, every `round(..., 4)`, every `evidence` lookup must be character-identical — that block is business logic living in `main.py` and the `git diff --stat` guard in Step 12 does *not* cover `main.py`. Diff it by eye, or:

```bash
cd /path/to/repo
git show develop:filtering-service/main.py | sed -n '80,112p' > /tmp/dims_before.txt
sed -n '/dims_dict = {/,/^        }$/p' filtering-service/main.py > /tmp/dims_after.txt
diff <(sed 's/^[[:space:]]*//' /tmp/dims_before.txt) <(sed 's/^[[:space:]]*//' /tmp/dims_after.txt)
```

Expected: no output (the `sed 's/^ *//'` strips leading whitespace so indentation changes from the move do not register; the *content* must match).

```bash
cd /path/to/repo/filtering-service && .venv/bin/pytest -q
```

Expected: full suite green. `filtering-service/pytest.ini` sets `asyncio_mode = auto`; the explicit markers are harmless there.

### Step 9 — Refactor dedup-service

**dedup-service needs a different failing test from the other five, and the plan gets this wrong.** Task 9 Step 6 says "a run folder missing `scored_records.jsonl`" — that test cannot fail. `dedup-service/reader.py:6-8` returns silently when the file is absent:

```python
def read_scored_records(run_dir: Path | str) -> Iterator[dict]:
    path = Path(run_dir) / "scored_records.jsonl"
    if not path.exists():
        return
```

and `_run_pipeline` never reads `run_config.json` at all, so a dedup stage on an empty run folder legitimately **succeeds with zero records**. Use a corrupt input instead — the honest, deterministic failure for this service is a malformed JSONL line, which raises `json.JSONDecodeError` out of the reader's generator:

```bash
cd /path/to/repo/dedup-service
cat > tests/test_run_state_wiring.py <<'EOF'
import pytest
from httpx import ASGITransport, AsyncClient

import main as m
import run_state


@pytest.mark.asyncio
async def test_pipeline_marks_stage_failed_when_input_is_corrupt(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_broken"
    run_dir.mkdir()
    # unparseable input — _run_pipeline must record the failure, not vanish
    (run_dir / "scored_records.jsonl").write_text("{not json}\n", encoding="utf-8")
    await m._run_pipeline("run_broken")

    state = run_state.read_state(run_dir)
    assert state["stages"]["dedup"]["status"] == "failed"
    assert state["status"] == "failed"
    assert state["stages"]["dedup"]["error"]
    assert state["stages"]["storage"]["status"] == "pending"


@pytest.mark.asyncio
async def test_pipeline_succeeds_on_an_empty_run(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_empty"
    run_dir.mkdir()
    monkeypatch.setattr(m, "trigger_storage_service", _noop_trigger)
    await m._run_pipeline("run_empty")

    state = run_state.read_state(run_dir)
    assert state["stages"]["dedup"]["status"] == "succeeded"
    assert state["stages"]["dedup"]["counts"] == {"passed": 0, "dropped": 0}
    assert state["status"] == "running"


async def _noop_trigger(**kwargs):
    return None


@pytest.mark.asyncio
async def test_status_endpoint_returns_state_and_404s_when_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_state.init_state(tmp_path / "run_abc", run_id="run_abc")

    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.get("/dedup/status/run_abc")
        missing = await client.get("/dedup/status/nope")

    assert ok.status_code == 200
    assert ok.json()["run_id"] == "run_abc"
    assert missing.status_code == 404
EOF
.venv/bin/pytest tests/test_run_state_wiring.py -q
```

Expected: 3 failed — `json.decoder.JSONDecodeError` out of the first, `FileNotFoundError` on `run_state.json` out of the second, `404 == 200` out of the third. The second test is the reason the corrupt-input variant is needed: it pins that an empty run is a *success*, not a failure, so nobody later "fixes" the reader into raising.

`dedup-service/pytest.ini` has `testpaths = tests` but **no** `asyncio_mode`, so the `@pytest.mark.asyncio` markers here are mandatory. `pytest-asyncio==0.23.6` is already in `dedup-service/requirements.txt`.

Shell:

```python
async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    run_state.start_stage(run_dir, "dedup")
    try:
        counts = await _dedup(run_id, run_dir)
    except Exception as e:
        logger.exception("Dedup failed for run %s", run_id)
        run_state.fail_stage(run_dir, "dedup", e)
        return
    run_state.finish_stage(run_dir, "dedup", counts=counts)

    try:
        await trigger_storage_service(run_id=run_id, url=settings.storage_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger storage service: %s", e)
        run_state.fail_stage(run_dir, "storage", f"trigger failed: {e}")
```

`_dedup` is the old body (current lines 36–99) with signature `async def _dedup(run_id: str, run_dir: Path) -> dict:`. `base_path = Path(settings.output_base_path)` stays inside the helper where it is today. Counters:

```diff
     registry = DedupRegistry(base_path=base_path)
     writer = DedupWriter(run_dir=run_dir)
 
+    passed = 0
+    dropped = 0
     for record in read_scored_records(run_dir):
@@
             writer.write_passed(record, dedup_block=dedup_block)
+            passed += 1
             continue
 
         stale = is_stale(entry["last_seen_at"], window_days=settings.freshness_window_days)
         if not stale:
             writer.write_dropped(record, drop_reason="duplicate_recent")
+            dropped += 1
             continue
@@
         writer.write_passed(record, dedup_block=dedup_block)
+        passed += 1
 
     registry.save()
+
+    return {"passed": passed, "dropped": dropped}
```

**`registry.save()` stays inside `_dedup`, above the `return`.** That is deliberate: if the record loop raises halfway, the exception propagates before `save()`, the on-disk `outputs/dedup_registry.json` is left at its last consistent version, and the state file says `dedup: failed`. Hoisting `save()` into the shell would persist a half-updated cross-run registry under a `failed` stage — the worst of both worlds.

Imports: `from fastapi.responses import JSONResponse`, `import run_state`. Status route at `/dedup/status/{run_id}`.

```bash
cd /path/to/repo/dedup-service && .venv/bin/pytest -q
```

Expected: full suite green, `dedup-service/registry.py` untouched.

### Step 10 — Refactor storage-service

```bash
cd /path/to/repo/storage-service
cat > tests/test_run_state_wiring.py <<'EOF'
import pytest
from httpx import ASGITransport, AsyncClient

import main as m
import run_state


@pytest.mark.asyncio
async def test_pipeline_marks_stage_failed_when_config_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_broken"
    run_dir.mkdir()
    await m._run_pipeline("run_broken")

    state = run_state.read_state(run_dir)
    assert state["stages"]["storage"]["status"] == "failed"
    assert state["status"] == "failed"
    assert "run_config.json" in state["stages"]["storage"]["error"]
    assert state["stages"]["reporting"]["status"] == "pending"


@pytest.mark.asyncio
async def test_status_endpoint_returns_state_and_404s_when_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_state.init_state(tmp_path / "run_abc", run_id="run_abc")

    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.get("/store/status/run_abc")
        missing = await client.get("/store/status/nope")

    assert ok.status_code == 200
    assert ok.json()["run_id"] == "run_abc"
    assert missing.status_code == 404
EOF
.venv/bin/pytest tests/test_run_state_wiring.py -q
```

Expected: 2 failed.

Shell: stage `storage`, helper `_store`, downstream `reporting`, status route `/store/status/{run_id}`.

`_store` is the cleanest of the six: storage already materializes both lists, so it needs **zero** new counter variables — only the `return`:

```diff
-async def _run_pipeline(run_id: str) -> None:
-    run_dir = Path(settings.output_base_path) / run_id
+async def _store(run_id: str, run_dir: Path) -> dict:
     config = json.loads((run_dir / "run_config.json").read_text())
@@
     write_summary(summary, run_dir=run_dir)
-
-    try:
-        await trigger_reporting_service(run_id=run_id, url=settings.reporting_service_url)
-    except TriggerError as e:
-        logger.error("Failed to trigger reporting service: %s", e)
+
+    return {"stored": len(records), "dropped": len(dropped)}
```

`pipeline_counts`, `build_summary` and `write_summary` are untouched — `summary.json` must stay byte-identical in shape, and `_count_stage` stays exactly where it is at the bottom of the module.

```bash
cd /path/to/repo/storage-service && .venv/bin/pytest -q
```

Expected: full suite green, `storage-service/summarizer.py` and `storage-service/flattener.py` untouched.

### Step 11 — Refactor reporting-service (the terminal stage)

Reporting is the one service that does **not** get a helper extraction. Its body has no trailing trigger to strip (it is the end of the chain), it already has an early-return failure path for a missing `summary.json`, and its per-section loop deliberately tolerates failures — so the state calls go in place, around the existing structure. This is the "in-place variant".

Failing test:

```bash
cd /path/to/repo/reporting-service
cat > tests/test_run_state_wiring.py <<'EOF'
import csv
import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

import main as m
import run_state


def _seed(run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "run_id": run_dir.name,
        "label": "Test",
        "completed_at": "2026-05-12T10:00:00Z",
        "pipeline_counts": {"scraped": 10, "enriched": 8, "scored": 6, "deduped": 5, "stored": 4},
        "drop_summary": {},
        "tier_distribution": {
            "HOT": {"count": 2, "pct": 50},
            "WARM": {"count": 2, "pct": 50},
            "COLD": {"count": 0, "pct": 0},
        },
        "score_distribution": {"min": 0.5, "max": 0.9, "mean": 0.7, "median": 0.7},
        "dedup_summary": {
            "new_companies": 4, "revisited_companies": 0,
            "score_improved": 0, "score_declined": 0, "score_stable": 0,
        },
        "leads_with_verified_email": 3,
        "leads_with_cnpj_verified": 4,
        "breakdown_by_niche": {"fintech": 4},
        "breakdown_by_city": {"São Paulo": 4},
        "top_leads": [],
    }
    (run_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")

    rows = [{
        "domain": "a.com", "company_name": "A", "final_score": "0.85", "tier": "HOT",
        "contact_name": "Ana", "contact_role": "CTO", "contact_email": "ana@a.com",
        "cnpj_verified": "True", "linkedin_url": "", "niche": "fintech",
        "hq_city": "SP", "headcount_range": "51-100",
        "score_direction": "", "previous_score": "", "score_delta": "",
        "tech_stack_detected": "AWS",
    }]
    with (run_dir / "leads.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.asyncio
async def test_reporting_success_closes_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_done"
    _seed(run_dir)
    run_state.init_state(run_dir, run_id="run_done")
    await m._run_pipeline("run_done")

    state = run_state.read_state(run_dir)
    assert state["stages"]["reporting"]["status"] == "succeeded"
    assert state["status"] == "succeeded"
    assert "failed_sections" in state["stages"]["reporting"]["counts"]
    assert (run_dir / "report.md").exists()


@pytest.mark.asyncio
async def test_reporting_missing_summary_fails_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_nosummary"
    run_dir.mkdir()
    await m._run_pipeline("run_nosummary")

    state = run_state.read_state(run_dir)
    assert state["stages"]["reporting"]["status"] == "failed"
    assert state["status"] == "failed"
    assert "summary.json" in state["stages"]["reporting"]["error"]
    assert not (run_dir / "report.md").exists()


@pytest.mark.asyncio
async def test_reporting_self_heals_a_run_with_no_state_file(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_legacy"
    _seed(run_dir)
    # no init_state — a run folder created before this feature existed
    await m._run_pipeline("run_legacy")

    state = run_state.read_state(run_dir)
    assert state["run_id"] == "run_legacy"
    assert state["status"] == "succeeded"


@pytest.mark.asyncio
async def test_status_endpoint_returns_state_and_404s_when_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_state.init_state(tmp_path / "run_abc", run_id="run_abc")

    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.get("/report/status/run_abc")
        missing = await client.get("/report/status/nope")

    assert ok.status_code == 200
    assert ok.json()["run_id"] == "run_abc"
    assert missing.status_code == 404
EOF
.venv/bin/pytest tests/test_run_state_wiring.py -q
```

Expected: 4 failed, all with `FileNotFoundError: .../run_state.json` except the last (`404 == 200`). The `_seed` helper is the summary and `leads.csv` shape from the repo's existing reporting test (`tests/test_main.py:20-61`), so every section renders and nothing is invented.

`reporting-service/main.py` **before**, lines 34–75:

```python
async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id

    try:
        summary = read_summary(run_dir)
    except FileNotFoundError:
        logger.error("summary.json missing for run %s — cannot generate report", run_id)
        return

    leads = read_top_leads(run_dir, count=settings.top_leads_count)

    section_fns = [
        ("header", lambda: render_header(summary, run_dir=str(run_dir))),
        ("funnel", lambda: render_funnel(summary)),
        ("tiers", lambda: render_tiers(summary)),
        ("top_leads", lambda: render_top_leads(leads)),
        ("improved", lambda: render_improved(summary, leads)),
        ("breakdowns", lambda: render_breakdowns(summary)),
        ("quality", lambda: render_quality(summary, leads)),
    ]

    parts = []
    for name, fn in section_fns:
        try:
            parts.append(fn())
        except Exception as e:
            logger.warning("Section '%s' failed: %s", name, e)
            parts.append(f"\n> Section '{name}' failed to render: {e}\n\n---\n")

    report_md = "\n".join(parts)
    report_path = run_dir / "report.md"
    report_path.write_text(report_md, encoding="utf-8")

    stored = summary.get("pipeline_counts", {}).get("stored", 0)
    tiers = summary.get("tier_distribution", {})
    hot = tiers.get("HOT", {}).get("count", 0)
    warm = tiers.get("WARM", {}).get("count", 0)
    cold = tiers.get("COLD", {}).get("count", 0)
    top_score = summary.get("score_distribution", {}).get("max", 0)

    print(f"Report written: {report_path.absolute()}")
    print(f"{run_id} — {stored} leads stored ({hot} HOT, {warm} WARM, {cold} COLD) — top score: {top_score}")
```

**After** — the section list, the tolerant loop, the `report.md` write and both `print` lines are all unchanged; only indentation shifts where they enter the `try`:

```diff
 async def _run_pipeline(run_id: str) -> None:
     run_dir = Path(settings.output_base_path) / run_id
+    run_state.start_stage(run_dir, "reporting")
 
     try:
         summary = read_summary(run_dir)
-    except FileNotFoundError:
+    except FileNotFoundError as e:
         logger.error("summary.json missing for run %s — cannot generate report", run_id)
+        run_state.fail_stage(run_dir, "reporting", f"summary.json missing: {e}")
         return
 
-    leads = read_top_leads(run_dir, count=settings.top_leads_count)
-
-    section_fns = [
-        ("header", lambda: render_header(summary, run_dir=str(run_dir))),
-        ("funnel", lambda: render_funnel(summary)),
-        ("tiers", lambda: render_tiers(summary)),
-        ("top_leads", lambda: render_top_leads(leads)),
-        ("improved", lambda: render_improved(summary, leads)),
-        ("breakdowns", lambda: render_breakdowns(summary)),
-        ("quality", lambda: render_quality(summary, leads)),
-    ]
-
-    parts = []
-    for name, fn in section_fns:
-        try:
-            parts.append(fn())
-        except Exception as e:
-            logger.warning("Section '%s' failed: %s", name, e)
-            parts.append(f"\n> Section '{name}' failed to render: {e}\n\n---\n")
-
-    report_md = "\n".join(parts)
-    report_path = run_dir / "report.md"
-    report_path.write_text(report_md, encoding="utf-8")
-
-    stored = summary.get("pipeline_counts", {}).get("stored", 0)
-    tiers = summary.get("tier_distribution", {})
-    hot = tiers.get("HOT", {}).get("count", 0)
-    warm = tiers.get("WARM", {}).get("count", 0)
-    cold = tiers.get("COLD", {}).get("count", 0)
-    top_score = summary.get("score_distribution", {}).get("max", 0)
-
-    print(f"Report written: {report_path.absolute()}")
-    print(f"{run_id} — {stored} leads stored ({hot} HOT, {warm} WARM, {cold} COLD) — top score: {top_score}")
+    failed_sections = []
+    try:
+        leads = read_top_leads(run_dir, count=settings.top_leads_count)
+
+        section_fns = [
+            ("header", lambda: render_header(summary, run_dir=str(run_dir))),
+            ("funnel", lambda: render_funnel(summary)),
+            ("tiers", lambda: render_tiers(summary)),
+            ("top_leads", lambda: render_top_leads(leads)),
+            ("improved", lambda: render_improved(summary, leads)),
+            ("breakdowns", lambda: render_breakdowns(summary)),
+            ("quality", lambda: render_quality(summary, leads)),
+        ]
+
+        parts = []
+        for name, fn in section_fns:
+            try:
+                parts.append(fn())
+            except Exception as e:
+                logger.warning("Section '%s' failed: %s", name, e)
+                parts.append(f"\n> Section '{name}' failed to render: {e}\n\n---\n")
+                failed_sections.append(name)
+
+        report_md = "\n".join(parts)
+        report_path = run_dir / "report.md"
+        report_path.write_text(report_md, encoding="utf-8")
+
+        stored = summary.get("pipeline_counts", {}).get("stored", 0)
+        tiers = summary.get("tier_distribution", {})
+        hot = tiers.get("HOT", {}).get("count", 0)
+        warm = tiers.get("WARM", {}).get("count", 0)
+        cold = tiers.get("COLD", {}).get("count", 0)
+        top_score = summary.get("score_distribution", {}).get("max", 0)
+
+        print(f"Report written: {report_path.absolute()}")
+        print(f"{run_id} — {stored} leads stored ({hot} HOT, {warm} WARM, {cold} COLD) — top score: {top_score}")
+    except Exception as e:
+        logger.exception("Reporting failed for run %s", run_id)
+        run_state.fail_stage(run_dir, "reporting", e)
+        return
+
+    run_state.finish_stage(run_dir, "reporting", counts={"failed_sections": len(failed_sections)})
```

Two notes on that diff:

- The per-section `try/except Exception` **inside** the loop stays first in line, so a broken section is still absorbed into the report as a `> Section '...' failed to render` note — unchanged behaviour, now also counted. The outer `try` only catches what the loop does not: a failure of `read_top_leads`, `"\n".join`, or the `report.md` write.
- The plan's version tracks a `rendered` list of `(name, ok)` tuples. `failed_sections` is a plain list of names — same count, one fewer moving part, and it does not touch the existing `parts.append` lines.

Plus the status route and imports:

```diff
+from fastapi.responses import JSONResponse
 from pydantic import BaseModel
 
+import run_state
 from config import settings
```

```python
@app.get("/report/status/{run_id}")
async def report_status(run_id: str):
    run_dir = Path(settings.output_base_path) / run_id
    try:
        return run_state.read_state(run_dir)
    except FileNotFoundError:
        return JSONResponse(status_code=404, content={"detail": f"no state for run {run_id}"})
```

```bash
cd /path/to/repo/reporting-service && .venv/bin/pytest -q
```

Expected: full suite green — the 10 `test_run_state.py`, the 4 new wiring tests, and (after Task 2) the moved `test_main.py` / `test_reader.py` / `test_sections/` tests. **`test_report_creates_report_md` must still pass**: reporting still writes `report.md` for a healthy run.

### Step 12 — Prove no business logic drifted

```bash
cd /path/to/repo
git diff --stat develop -- '*/scoring/*' '*/hard_filter.py' '*/summarizer.py' '*/flattener.py' '*/registry.py'
```

Expected: **empty output**, exit 0. Any line here means the refactor leaked into business logic — revert that file and redo the move.

Then the sanity checks the guard cannot see:

```bash
cd /path/to/repo
git diff --stat develop -- '*/main.py'
git diff develop -- '*/writer.py' '*/reader.py' '*/normalizer.py' '*/guardrails.py' '*/tier_classifier.py' \
  '*/evidence.py' '*/delta.py' '*/freshness.py' '*/merger.py' '*/disqualifier.py' '*/scorer_update.py' \
  '*/leads_writer.py' '*/contacts_writer.py' '*/initializer.py' '*/deriver.py' '*/trigger.py' '*/config.py' \
  '*/llm_client.py' '*/agent.py' '*/browser.py' '*/models.py' '*/sections/*' '*/adapters/*' '*/jobs/*' '*/clients/*'
```

Expected: the first lists exactly 7 changed `main.py` files and nothing else; the second is **empty**. Only `main.py` × 7, the new `run_state.py` × 7, and the new test files may change in this section. (`reporting-service/config.py` changes in Task 5, not here.)

And the copy-identity check:

```bash
cd /path/to/repo
md5sum */run_state.py
md5sum */run_state.py | awk '{print $1}' | sort -u | wc -l   # expect 1
md5sum */tests/test_run_state.py | awk '{print $1}' | sort -u | wc -l   # expect 1
```

Expected: 7 lines with the same hash, then `1`, then `1`.

> **This check is the maintenance cost you accepted.** Copy-paste was chosen over a shared package because a shared package would require changing every `Dockerfile`'s build context away from `COPY . .` (and therefore `docker-compose.yml`'s per-service `build:` paths), which the Global Constraints forbid. The price: **every future edit to `run_state.py` must be made seven times.** There is no import, no version, no CI check protecting you other than that `md5sum` line. Put it in the CI workflow from Task 6, and re-run it before every commit that touches `run_state.py`. Seven copies that have silently diverged are strictly worse than the fire-and-forget code you replaced, because the state file would then lie differently in different stages.

### Step 13 — End-to-end proof: the happy path

Run the whole suite first, then the real thing.

```bash
cd /path/to/repo
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  echo "=== $svc"; (cd "$svc" && .venv/bin/pytest -q | tail -2)
done
```

Expected: seven green summaries, zero failures, zero errors.

Now the mock run. Storage + reporting only — that pair needs no LLM, no Ollama, no Obscura, and `outputs/run_mock_test/` already contains the `deduped_records.jsonl` (4 records), `dropped_records.jsonl` (3 records) and `run_config.json` they consume.

```bash
cd /path/to/repo
docker compose up -d --build storage-service reporting-service
rm -f outputs/run_mock_test/run_state.json
curl -fsS -X POST http://localhost:8005/store/run \
  -H "Content-Type: application/json" \
  -d '{"run_id":"run_mock_test"}'
```

Expected: `{"run_id":"run_mock_test","status":"accepted"}` — the `202` contract is unchanged; that is the point of the fix, not a change to it.

```bash
sleep 8
curl -fsS http://localhost:8006/report/status/run_mock_test | python3 -m json.tool
```

Expected — a state file that was self-healed into existence by `_load` (nothing ever called `init_state` for this run, because config-service was not involved):

```json
{
    "run_id": "run_mock_test",
    "status": "succeeded",
    "current_stage": "reporting",
    "updated_at": "...",
    "stages": {
        "config":     {"status": "pending",   "started_at": null, "finished_at": null, "counts": {}, "error": null},
        "scraping":   {"status": "pending",   "started_at": null, "finished_at": null, "counts": {}, "error": null},
        "enrichment": {"status": "pending",   "started_at": null, "finished_at": null, "counts": {}, "error": null},
        "filtering":  {"status": "pending",   "started_at": null, "finished_at": null, "counts": {}, "error": null},
        "dedup":      {"status": "pending",   "started_at": null, "finished_at": null, "counts": {}, "error": null},
        "storage":    {"status": "succeeded", "started_at": "...", "finished_at": "...", "counts": {"stored": 4, "dropped": 3}, "error": null},
        "reporting":  {"status": "succeeded", "started_at": "...", "finished_at": "...", "counts": {"failed_sections": 0}, "error": null}
    }
}
```

The three assertions that matter: `stages.storage.status == "succeeded"` with `counts.stored == 4`, `stages.reporting.status == "succeeded"`, and top-level `"status": "succeeded"` — set by `finish_stage` because `reporting` is `STAGES[-1]`. The five `pending` stages are correct: nothing ran them in this partial-pipeline test.

Cross-check that the same state is readable from the other service too (both mount the same `./outputs` volume, so both see the same file):

```bash
curl -fsS http://localhost:8005/store/status/run_mock_test | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['status'], d['stages']['storage']['counts'])"
```

Expected: `succeeded {'stored': 4, 'dropped': 3}`.

### Step 14 — End-to-end proof: the failure path

**This is the whole point of the fix.** Before this change, the command below produced a `202`, a log line nobody reads, and no other trace anywhere.

```bash
cd /path/to/repo
curl -isS -X POST http://localhost:8005/store/run \
  -H "Content-Type: application/json" \
  -d '{"run_id":"run_does_not_exist"}' | head -1
```

Expected: `HTTP/1.1 202 Accepted`. The trigger contract does not change — callers still fire and forget.

```bash
sleep 3
curl -sS http://localhost:8005/store/status/run_does_not_exist | python3 -m json.tool
```

Expected:

```json
{
    "run_id": "run_does_not_exist",
    "status": "failed",
    "current_stage": "storage",
    "updated_at": "...",
    "stages": {
        "config":     {"status": "pending", "...": "..."},
        "scraping":   {"status": "pending", "...": "..."},
        "enrichment": {"status": "pending", "...": "..."},
        "filtering":  {"status": "pending", "...": "..."},
        "dedup":      {"status": "pending", "...": "..."},
        "storage":    {
            "status": "failed",
            "started_at": "...",
            "finished_at": "...",
            "counts": {},
            "error": "[Errno 2] No such file or directory: '/app/outputs/run_does_not_exist/run_config.json'"
        },
        "reporting":  {"status": "pending", "...": "..."}
    }
}
```

Assert exactly three things: `stages.storage.status == "failed"`, `stages.storage.error` contains the real exception text, and `stages.reporting.status == "pending"` — the chain stopped and said so. One-liner:

```bash
curl -sS http://localhost:8005/store/status/run_does_not_exist \
  | python3 -c "import json,sys; d=json.load(sys.stdin); s=d['stages']; assert d['status']=='failed'; assert s['storage']['status']=='failed'; assert 'run_config.json' in s['storage']['error']; assert s['reporting']['status']=='pending'; print('FAILURE SURFACE OK')"
```

Expected: `FAILURE SURFACE OK`.

Note the side effect: `_load`'s self-heal created `outputs/run_does_not_exist/` to hold the state file. That is intended — a failure with no folder to record it in would be no better than the log line. Clean it up and shut down:

```bash
cd /path/to/repo
rm -rf outputs/run_does_not_exist
docker compose down
git status --porcelain outputs/
```

Expected: `outputs/run_mock_test/run_state.json` shows as untracked or ignored (Task 1's `.gitignore` has `outputs/*` with negations for `dedup_registry.json` and `run_mock_test/`; decide once whether the mock run's `run_state.json` is a tracked fixture — the plan does not list it as one, so leave it untracked and add `outputs/run_mock_test/run_state.json` to `.gitignore` if it keeps showing up).

### Step 15 — Commit

Three commits, matching the plan's task boundaries:

```bash
cd /path/to/repo
git add config-service
git commit -m "feat(observability): add run_state module and wire config-service"

git add scraping-service enrichment-service filtering-service
git commit -m "feat(observability): track run state in scraping, enrichment, filtering"

git add dedup-service storage-service reporting-service
git commit -m "feat(observability): track run state in dedup, storage, reporting"
```

Expected: `git show --stat HEAD~2`, `HEAD~1` and `HEAD` list only `main.py`, `run_state.py` and test files. If any commit contains `__pycache__` or `venv/`, Task 1 was not done — reset and do it first.

---

## Verification

Run all of these from the repo root. Every one must produce the stated result before you call this section done.

```bash
# 1. Seven identical copies of the module and of its test file
md5sum */run_state.py | awk '{print $1}' | sort -u | wc -l              # 1
md5sum */tests/test_run_state.py | awk '{print $1}' | sort -u | wc -l   # 1

# 2. Seven services, seven stages, seven status routes
grep -c "import run_state" */main.py                                    # 1 for each of 7
grep -n "status/{run_id}" */main.py                                     # 7 lines, one per service
grep -o 'STAGES = ([^)]*)' config-service/run_state.py                  # the 7 stage names, in order

# 3. No business-logic drift
git diff --stat develop -- '*/scoring/*' '*/hard_filter.py' '*/summarizer.py' '*/flattener.py' '*/registry.py'   # empty
git diff --stat develop -- '*/main.py' | tail -1                        # 7 files changed

# 4. Every suite green, existing tests untouched
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  echo "=== $svc"; (cd "$svc" && .venv/bin/pytest -q | tail -2)
done

# 5. Every _run_pipeline records its outcome — no bare body left
grep -n "run_state.start_stage" */main.py                               # 7 lines
grep -c "run_state.fail_stage" */main.py                                # config 1, reporting 2, others 2
grep -n "run_state.finish_stage" */main.py                              # 7 lines

# 6. The trigger contract is unchanged
grep -n "status_code=202" */main.py                                     # 7 lines, one per /run route
grep -c "asyncio.create_task" */main.py                                 # 6 services still 1, config-service 0
```

Then the two runtime proofs from Steps 13 and 14: `"status": "succeeded"` on the mock happy path, and `stages.storage.status == "failed"` on the deliberate-failure path.

One more check worth doing by hand — the failure surface only works if the *shell* cannot itself raise before it records anything. Confirm each of the six `_run_pipeline` functions has exactly this shape and nothing before `start_stage` except the `run_dir` assignment:

```bash
for svc in scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  echo "=== $svc"; sed -n '/^async def _run_pipeline/,/^    run_state.start_stage/p' "$svc/main.py"
done
```

Expected: three lines per service — the `def`, the `run_dir = Path(settings.output_base_path) / run_id`, and the `start_stage` call.

## Rollback

Nothing here is destructive and nothing migrates data, so rollback is a plain revert.

Full rollback (all three commits):

```bash
cd /path/to/repo
git revert --no-edit HEAD HEAD~1 HEAD~2
find outputs -name run_state.json -delete
find outputs -name 'run_state.json.tmp' -delete
```

Expected: `grep -rn "run_state" */main.py` returns nothing, and every service's suite still passes (the new test files are removed by the revert along with the module).

Partial rollback — one service at a time, if a single refactor turns out to be wrong:

```bash
cd /path/to/repo
git checkout develop -- <svc>/main.py
rm -f <svc>/run_state.py <svc>/tests/test_run_state.py <svc>/tests/test_run_state_wiring.py
(cd <svc> && .venv/bin/pytest -q)
```

Expected: that service's pre-existing suite passes. The other six keep working: `run_state.json` is additive, and `_load` self-heals whatever a reverted service leaves behind. A reverted service simply stops updating its stage, which stays `pending` — you get a partial state file, not a broken one.

The leftover `run_state.json` files in `outputs/` are inert. No service reads them for control flow; only `read_state` (the status routes) and `_load` touch them. Deleting them is optional and always safe.

## Notes & Gotchas

**Deviations from the plan, and why.** Four, all of them noted at the step where they apply:

1. `run_state.py` validates the stage name *before* `_load`, so a rejected call cannot leave a state file behind as a side effect (Step 3, deviation 1).
2. `_load` also catches `NotADirectoryError` (Step 3, deviation 2).
3. **The plan's dedup wiring test cannot fail.** Task 9 Step 6 prescribes "a run folder missing `scored_records.jsonl`", but `dedup-service/reader.py` returns silently on a missing file and `dedup-service/main.py` never reads `run_config.json` — so that run legitimately *succeeds* with zero records. Step 9 above uses a corrupt `scored_records.jsonl` instead, and adds a test pinning that an empty run is a success.
4. Reporting counts a `failed_sections` list of names rather than the plan's `rendered` list of `(name, ok)` tuples. Same number, smaller diff (Step 11).

**`/health` does not exist.** The plan says to add the status route "after the `/health` route". No service has one — `grep -rn health */main.py` is empty. `/health` arrives with Task 4 (compose healthchecks). Put the status route after the service's `/run` route and let Task 4 land wherever it likes.

**config-service is not like the others.** It has no `asyncio.create_task`, no `_run_pipeline`, no module-level `settings` (it uses `Settings = Depends(get_settings)`, a fresh `Settings()` per request). Hence: its tests use `monkeypatch.setenv("OUTPUT_BASE_PATH", ...)` rather than `monkeypatch.setattr(m.settings, ...)`, and its state calls sit inline in `config_run`. Do not try to give it a helper.

**`init_state` is called exactly once, by config-service, after `initialize_run`.** Order matters: `initialize_run` raises `RunAlreadyExistsError` when the run folder exists (`config-service/initializer.py:15-16`), so creating `run_state.json` first would turn every run into a 409. Every other service only ever calls `start_stage` / `finish_stage` / `fail_stage`, and relies on `_load`'s self-heal when config-service was skipped.

**A failed run never recovers to `succeeded`.** `fail_stage` sets the top-level `status` to `"failed"` unconditionally, and `finish_stage` refuses to overwrite `"failed"`. So if a trigger fails and you later re-fire that stage by hand, the stage itself goes `running` → `succeeded` but the run stays `failed` for good. That is the contract you chose ("failed the instant any stage fails") and the `test_failed_run_stays_failed_when_a_later_stage_succeeds` test pins it. If you ever want re-runs to clear the flag, that is a new `reset_stage` function — added to all seven copies — not a tweak to `finish_stage`.

**`counts` is diagnostic, not authoritative.** `summary.json` remains the single source of truth for the funnel; its shape must stay byte-identical. Do not start deriving report numbers from `run_state.json`, and do not "fix" a disagreement between the two by editing `summarizer.py`. A disagreement is a finding, not a bug to be smoothed over — in particular, `filtering.counts.errors > 0` explains exactly why `summary.json`'s `scored` count can be lower than `enriched` with no corresponding drop records.

**`os.replace` is atomic, not durable.** A power loss between the write and the OS flushing the directory entry can lose the last update. There is no `fsync`, deliberately — this is diagnostic state on a bind-mounted host directory, and one `fsync` per stage transition would be seven fsyncs per run for no benefit. Do not add one to only some of the seven copies.

**Concurrency.** Two services writing `run_state.json` at the same instant is a lost update: `_load` → mutate → `_commit` is not locked. In this pipeline it cannot happen — stages are strictly sequential, and a service only touches its own stage plus the next one's failure flag. If a future change makes two stages run in parallel, this module needs a lock, in all seven copies.

**Run folder created by a failure.** `_commit` does `path.parent.mkdir(parents=True, exist_ok=True)`, so failing a stage for a run\_id that never existed creates `outputs/{run_id}/` containing only `run_state.json`. That is intentional (Step 14) — but it means a typo'd `run_id` in a `curl` leaves a directory behind. `rm -rf` it.

**`.tmp` files.** If you ever see `outputs/*/run_state.json.tmp` on disk, a process died mid-write. It is harmless — the next `_commit` overwrites it — but `test_write_is_atomic_no_tmp_left_behind` exists to catch a regression where `os.replace` gets dropped. Add `run_state.json.tmp` to the `outputs/` ignore rules if it bothers you.

**Do not add `run_state.py` to any `requirements.txt`.** It is a stdlib-only local module, picked up by `COPY . .` and imported as a top-level module because `WORKDIR /app` puts the service root on `sys.path`. That is also why the tests import it as a bare `import run_state`.
