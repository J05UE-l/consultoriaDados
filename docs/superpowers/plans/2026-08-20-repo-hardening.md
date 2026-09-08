# Repo & Runtime Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the seven infrastructure/hygiene defects that make this repo hard to clone, run reliably, test, and debug — without changing any pipeline business logic.

**Architecture:** The pipeline is 7 independent FastAPI services chained by HTTP triggers, passing state through files in `outputs/{run_id}/`. This plan keeps that architecture untouched: git hygiene and Docker correctness are config-only changes; the new observability layer is one more file in the run folder (`run_state.json`) written by a per-service copy of a small `run_state.py` module, plus a read-only `GET /{svc}/status/{run_id}` endpoint per service. No new service, no database, no shared package.

**Tech Stack:** Python 3.12, FastAPI 0.111, pydantic 2.7 / pydantic-settings 2.2, httpx 0.27, pytest 8.2 + pytest-asyncio 0.23, Docker Compose v2, GitHub Actions, `uv` for local venvs.

**Spec:** This document (findings inline below — derived from a repo audit on 2026-08-20; no separate spec doc exists). Runtime behaviour reference: `RUNBOOK.md`. Architecture reference: `docs/project_overall.md`.

## Global Constraints

- Python **3.12** everywhere: container base `python:3.12-slim`, CI matrix `3.12`, local venvs created with `uv venv --python 3.12`. Local `python3.14` venvs get rebuilt, not kept.
- Dependency pins stay exactly as they are: `fastapi==0.111.0`, `uvicorn[standard]==0.29.0`, `pydantic==2.7.1`, `pydantic-settings==2.2.1`, `httpx==0.27.0`, `pytest==8.2.0`, `pytest-asyncio==0.23.6`. Do not upgrade any library in this plan.
- **No business-logic changes.** Scoring weights, hard filters, dedup thresholds, tier boundaries, CSV columns and `summary.json` shape must be byte-identical before and after, except for the new `run_state.json` file.
- **No history rewrite.** Git cleanup is `git rm --cached` + `.gitignore` only. No `filter-repo`, no force-push.
- `run_state.py` is **copy-pasted verbatim** into each of the 7 services (no shared package, no build-context change). All 7 copies must remain byte-identical.
- Stage names are fixed and lowercase: `config`, `scraping`, `enrichment`, `filtering`, `dedup`, `storage`, `reporting`.
- Branch: all work on `chore/repo-hardening` cut from `develop`; one commit per task; single merge at the end.
- Mock fixtures under `outputs/run_mock_test/` and `outputs/dedup_registry.json` stay **tracked** — they are test inputs, not run output.
- `TOP_LEADS_COUNT` is a single `.env` variable consumed by both storage-service and reporting-service. Default `10` in both `config.py` files.

---

## Findings This Plan Fixes (worst pain first)

| # | Finding | Task(s) |
|---|---|---|
| 1 | `dedup-service/venv/` (3945 files) + 1845 `__pycache__` files tracked in git; `.gitignore` covers none of it | Task 1 |
| 2 | reporting-service tests live in root `tests/` with `sys.path` hacks; `reporting-service/tests/` empty; no `pytest.ini` | Task 2 |
| 3 | compose pulls third-party `h4ckf0r0day/obscura:latest`; repo's own pinned `obscura/Dockerfile` unused | Task 3 |
| 4 | bare `depends_on`, no healthchecks, no restart policy, obsolete `version:` key, ollama model never pre-pulled | Task 4 |
| 5 | config drift: `TOP_LEADS_COUNT` 10 vs 15, dead `OLLAMA_*` env on enrichment, unpinned reporting requirements | Task 5 |
| 6 | no test runner, no CI, local venvs on 3.14 vs containers on 3.12 | Task 6 |
| 7 | every stage is fire-and-forget `asyncio.create_task`; failures only visible in logs; no run status surface | Tasks 7–10 |

---

## File Structure

**Created:**
- `.github/workflows/ci.yml` — CI: all 7 test suites on Python 3.12
- `Makefile` — local entry points (`install`, `test`, `up`, `down`, `mock`, `clean`)
- `<svc>/run_state.py` × 7 — run-state reader/writer (identical copies)
- `<svc>/tests/test_run_state.py` × 7 — tests for the copy in that service
- `reporting-service/conftest.py` — sys.path shim, mirrors `scraping-service/conftest.py`
- `reporting-service/pytest.ini` — testpaths + asyncio_mode

**Modified:**
- `.gitignore` — venv, `__pycache__`, `.pytest_cache`, run outputs
- `docker-compose.yml` — healthchecks, `depends_on` conditions, restart policy, obscura build, `ollama-init`, env cleanup
- `.env` / `.env.example` — add `TOP_LEADS_COUNT`
- `reporting-service/requirements.txt` — pin versions
- `reporting-service/config.py` — `top_leads_count` default 10
- `enrichment-service/config.py` — drop unused `ollama_*` settings
- `<svc>/main.py` × 7 — `run_state` calls in `_run_pipeline`, `GET /health`, `GET /{svc}/status/{run_id}`
- `RUNBOOK.md` — document Makefile, status endpoint, healthchecks

**Moved:**
- `tests/*` → `reporting-service/tests/*` (then root `tests/` deleted)

---

## Task 1: Git hygiene — stop tracking venvs and bytecode

**Files:**
- Modify: `.gitignore`
- Untrack (no content change): `dedup-service/venv/**`, all `**/__pycache__/**`, all `**/.pytest_cache/**`

**Interfaces:**
- Consumes: nothing
- Produces: a repo where `git ls-files | wc -l` is 217 instead of 4234; later tasks' `git add` commands no longer sweep in bytecode.

- [ ] **Step 1: Create the branch**

```bash
git checkout develop
git checkout -b chore/repo-hardening
```

- [ ] **Step 2: Record the baseline count (this is the "failing test")**

```bash
git ls-files | wc -l                    # expect 4234
git ls-files | grep -c "venv/"          # expect 3945
git ls-files | grep -c "__pycache__"    # expect 1845 (1773 of them inside dedup-service/venv)
```

- [ ] **Step 3: Write the new `.gitignore`**

```bash
cat > .gitignore <<'EOF'
# Local tooling
.worktrees/
.agora-code/
.claude/
.serena/
.mcp.json

# Secrets
.env

# Python
__pycache__/
*.py[cod]
.venv/
venv/
.pytest_cache/
.ruff_cache/

# Run output — mock fixtures are test inputs and stay tracked
outputs/*
!outputs/dedup_registry.json
!outputs/run_mock_test/
EOF
```

- [ ] **Step 4: Untrack the junk (working tree files are kept)**

```bash
git rm -r --cached --quiet dedup-service/venv
git ls-files | grep '__pycache__' | xargs -r git rm --cached --quiet
git ls-files | grep '\.pytest_cache' | xargs -r git rm --cached --quiet
```

- [ ] **Step 5: Verify counts dropped and no source file was removed**

```bash
git ls-files | wc -l                                   # expect 217
git ls-files | grep -c "venv/\|__pycache__"            # expect 0
git status --porcelain | grep '^D ' | grep -v 'venv/\|__pycache__\|pytest_cache' | wc -l   # expect 0
ls dedup-service/venv/bin/python                        # still present on disk
git ls-files outputs | head                             # mock fixtures still tracked
```

Expected: `outputs/dedup_registry.json` and `outputs/run_mock_test/*` still listed. If they vanished, the `.gitignore` negation is wrong — fix before committing.

- [ ] **Step 6: Verify the ignore rules actually hold**

```bash
git check-ignore -v dedup-service/venv/bin/python config-service/__pycache__/config.cpython-314.pyc outputs/run_001/leads.csv
git check-ignore -v outputs/run_mock_test/leads.csv    # expect NO output (not ignored)
```

- [ ] **Step 7: Commit**

```bash
git add .gitignore
git commit -m "chore: untrack venv and bytecode, tighten gitignore"
```

---

## Task 2: Move reporting-service tests into the service

**Files:**
- Create: `reporting-service/conftest.py`
- Create: `reporting-service/pytest.ini`
- Move: `tests/test_config.py`, `tests/test_main.py`, `tests/test_reader.py`, `tests/test_sections/*` → `reporting-service/tests/`
- Modify: the three moved top-level test files (delete their `sys.path.insert` preamble)
- Delete: root `tests/`

**Interfaces:**
- Consumes: nothing
- Produces: `cd reporting-service && pytest tests/ -q` works with zero path hacks — the invocation Task 6's Makefile and CI both rely on.

- [ ] **Step 1: Capture the current pass count (baseline to preserve)**

```bash
cd reporting-service && .venv/bin/pytest ../tests -q 2>&1 | tail -3
```

If reporting-service has no venv yet, use: `uv venv --python 3.12 .venv && .venv/bin/pip install -r requirements.txt` first. Note the number of passing tests — it must be identical at Step 6.

- [ ] **Step 2: Move the files with git**

```bash
git mv tests/test_config.py tests/test_main.py tests/test_reader.py reporting-service/tests/
git mv tests/test_sections reporting-service/tests/test_sections
touch reporting-service/tests/__init__.py
git add reporting-service/tests/__init__.py
rmdir tests 2>/dev/null || rm -rf tests
```

- [ ] **Step 3: Add the conftest shim (identical to `scraping-service/conftest.py`)**

```python
# reporting-service/conftest.py
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
```

- [ ] **Step 4: Add pytest.ini**

```ini
# reporting-service/pytest.ini
[pytest]
testpaths = tests
asyncio_mode = auto
```

- [ ] **Step 5: Strip the sys.path preamble from the moved tests**

Delete these three lines from the top of `reporting-service/tests/test_config.py`, `test_main.py`, and `test_reader.py` (any file that has them):

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))
```

Keep `from pathlib import Path` if the file body still uses `Path` (`test_main.py` does — check with `grep -n 'Path' <file>` before deleting the import).

- [ ] **Step 6: Run the tests from inside the service**

```bash
cd reporting-service && .venv/bin/pytest -q
```

Expected: same pass count as Step 1, 0 failures, 0 errors.

- [ ] **Step 7: Commit**

```bash
git add -A reporting-service docs
git commit -m "test: move reporting-service tests into the service, drop path hacks"
```

---

## Task 3: Build Obscura from the repo Dockerfile

**Files:**
- Modify: `docker-compose.yml` (the `obscura` service block)
- Reference (unchanged): `obscura/Dockerfile`

**Interfaces:**
- Consumes: nothing
- Produces: an `obscura` service built locally from pinned release v0.3.0, exposing CDP on 9222 — the endpoint Task 4's healthcheck probes and `scraping-service/browser.py` connects to.

- [ ] **Step 1: Confirm the current image is what compose uses, and the local Dockerfile is orphaned**

```bash
grep -n -A4 'obscura:' docker-compose.yml
grep -rn 'obscura' scraping-service/browser.py enrichment-service/config.py
```

- [ ] **Step 2: Replace the image reference with a build**

In `docker-compose.yml`, replace:

```yaml
  obscura:
    image: h4ckf0r0day/obscura:latest
    ports:
      - "9222:9222"
    command: ["obscura", "serve", "--port", "9222", "--stealth"]
```

with:

```yaml
  obscura:
    build: ./obscura
    ports:
      - "9222:9222"
```

The `command:` line goes away — `obscura/Dockerfile` already ends in `CMD ["obscura", "serve", "--port", "9222", "--stealth"]`, so keeping an override here just duplicates it.

- [ ] **Step 3: Build it**

```bash
docker compose build obscura
```

Expected: the image builds, downloading `obscura-x86_64-unknown-linux-gnu.zip` v0.3.0 from GitHub. If that release URL 404s, stop and report — the pin needs updating and that is a decision, not a fix to improvise.

- [ ] **Step 4: Verify it serves CDP**

```bash
docker compose up -d obscura
sleep 5
curl -fsS http://localhost:9222/json/version && echo OK
```

Expected: a JSON blob with browser/protocol version. Record the exact path that answered — Task 4's healthcheck must use the same one. If `/json/version` 404s, try `/json` and use whichever responds.

- [ ] **Step 5: Tear down and commit**

```bash
docker compose down
git add docker-compose.yml
git commit -m "build: build obscura from pinned local Dockerfile instead of third-party latest"
```

---

## Task 4: Compose correctness — healthchecks, ordering, restarts, model preload

**Files:**
- Modify: `docker-compose.yml`
- Modify: `config-service/main.py`, `scraping-service/main.py`, `enrichment-service/main.py`, `filtering-service/main.py`, `dedup-service/main.py`, `storage-service/main.py`, `reporting-service/main.py` (add `GET /health`)
- Test: `<svc>/tests/test_health.py` (7 files, one per service)

**Interfaces:**
- Consumes: Task 3's obscura build.
- Produces: `GET /health` → `{"status": "ok"}` on every service, used by compose healthchecks and by Task 6's CI smoke step.

- [ ] **Step 1: Write the failing health test for config-service**

```python
# config-service/tests/test_health.py
import pytest
from httpx import ASGITransport, AsyncClient

from main import app


@pytest.mark.asyncio
async def test_health_returns_ok():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
```

- [ ] **Step 2: Run it and watch it fail**

```bash
cd config-service && .venv/bin/pytest tests/test_health.py -q
```

Expected: FAIL — `assert 404 == 200`.

- [ ] **Step 3: Add the endpoint to config-service/main.py**

Insert directly after the `app = FastAPI(title="Config Service")` line:

```python
@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
```

- [ ] **Step 4: Verify it passes**

```bash
cd config-service && .venv/bin/pytest tests/test_health.py -q
```

Expected: 1 passed.

- [ ] **Step 5: Repeat Steps 1–4 for the other six services**

Same test file content in each `<svc>/tests/test_health.py` (the `from main import app` import resolves per-service via that service's conftest/pytest.ini), and the same three-line endpoint after each `app = FastAPI(...)` line in:
`scraping-service/main.py`, `enrichment-service/main.py`, `filtering-service/main.py`, `dedup-service/main.py`, `storage-service/main.py`, `reporting-service/main.py`.

Run each suite:

```bash
for svc in scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  (cd $svc && .venv/bin/pytest tests/test_health.py -q) || echo "FAILED: $svc"
done
```

- [ ] **Step 6: Drop the obsolete `version` key**

Delete the first line of `docker-compose.yml`:

```yaml
version: "3.8"
```

Compose v2 ignores it and warns about it.

- [ ] **Step 7: Add a healthcheck + restart policy to every Python service**

For each of the 7 service blocks, add (adjusting the port per service: config 8000, scraping 8001, enrichment 8002, filtering 8003, dedup 8004, storage 8005, reporting 8006):

```yaml
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=2).status == 200 else 1)"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 10s
```

`python` is guaranteed present — every service image is `python:3.12-slim`. Do not use `curl`; slim images do not ship it.

- [ ] **Step 8: Add healthchecks for obscura and ollama**

```yaml
  obscura:
    build: ./obscura
    ports:
      - "9222:9222"
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://localhost:9222/json/version"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 15s

  ollama:
    image: ollama/ollama:latest
    ports:
      - "11434:11434"
    volumes:
      - "ollama_data:/root/.ollama"
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "ollama", "list"]
      interval: 10s
      timeout: 5s
      retries: 10
      start_period: 20s
```

`curl` is available in the obscura image (its Dockerfile installs it). If Step 4 of Task 3 found a different working CDP path, use that path here instead of `/json/version`.

- [ ] **Step 9: Convert every `depends_on` to a condition form**

```yaml
  scraping-service:
    depends_on:
      obscura:
        condition: service_healthy
      ollama:
        condition: service_healthy

  enrichment-service:
    depends_on:
      obscura:
        condition: service_healthy
      ollama:
        condition: service_healthy

  filtering-service:
    depends_on:
      ollama:
        condition: service_healthy
```

Also add the downstream edges that are missing entirely, so `docker compose up` brings the chain up in order:

```yaml
  config-service:
    depends_on:
      scraping-service:
        condition: service_healthy

  dedup-service:
    depends_on:
      storage-service:
        condition: service_healthy

  storage-service:
    depends_on:
      reporting-service:
        condition: service_healthy
```

Do **not** add `enrichment-service → filtering-service` style edges beyond these; the graph must stay acyclic. Verify with Step 12.

- [ ] **Step 10: Add the one-shot model preload service**

```yaml
  ollama-init:
    image: ollama/ollama:latest
    depends_on:
      ollama:
        condition: service_healthy
    entrypoint: ["/bin/sh", "-c", "OLLAMA_HOST=http://ollama:11434 ollama pull ${LLM_MODEL:-qwen2.5:14b}"]
    restart: "no"
    profiles: ["ollama"]
```

Behind a profile so `LLM_PROVIDER=openai` users never trigger the ~10 GB pull. Ollama users run `docker compose --profile ollama up -d`.

- [ ] **Step 11: Validate the compose file**

```bash
docker compose config >/dev/null && echo "compose OK"
docker compose config | grep -c 'condition: service_healthy'                      # expect 8
docker compose --profile ollama config | grep -c 'condition: service_healthy'      # expect 9 (adds ollama-init)
```

- [ ] **Step 12: Prove ordering works end-to-end on the mock path**

```bash
docker compose up -d --build reporting-service storage-service
docker compose ps      # both must reach (healthy), not just Up
curl -fsS http://localhost:8005/health && curl -fsS http://localhost:8006/health
docker compose down
```

- [ ] **Step 13: Commit**

```bash
git add docker-compose.yml */main.py */tests/test_health.py
git commit -m "fix(docker): add healthchecks, ordered startup, restart policy, ollama preload"
```

---

## Task 5: Kill the config drift

**Files:**
- Modify: `.env.example`, `.env`
- Modify: `reporting-service/config.py:6` (`top_leads_count` default)
- Modify: `enrichment-service/config.py` (remove `ollama_host`, `ollama_model`)
- Modify: `reporting-service/requirements.txt` (pin versions)
- Modify: `docker-compose.yml` (inject `TOP_LEADS_COUNT` into both consumers, drop dead `OLLAMA_*` from enrichment)
- Test: `reporting-service/tests/test_config.py`, `storage-service/tests/test_config.py`, `enrichment-service/tests/test_config.py`

**Interfaces:**
- Consumes: nothing
- Produces: one `TOP_LEADS_COUNT` value shared by storage-service and reporting-service; both `Settings.top_leads_count` defaults are `10`.

- [ ] **Step 1: Write the failing test in reporting-service**

Replace the `top_leads_count` assertion in `reporting-service/tests/test_config.py` (it currently asserts `15`):

```python
def test_settings_defaults():
    s = Settings()
    assert s.top_leads_count == 10
    assert s.output_base_path == "./outputs"


def test_top_leads_count_from_env(monkeypatch):
    monkeypatch.setenv("TOP_LEADS_COUNT", "25")
    assert Settings().top_leads_count == 25
```

- [ ] **Step 2: Run it and watch it fail**

```bash
cd reporting-service && .venv/bin/pytest tests/test_config.py -q
```

Expected: FAIL — `assert 15 == 10`.

- [ ] **Step 3: Change the default**

In `reporting-service/config.py`, change `top_leads_count: int = 15` to:

```python
    top_leads_count: int = 10
```

- [ ] **Step 4: Verify both config suites pass**

```bash
cd reporting-service && .venv/bin/pytest tests/test_config.py -q
cd ../storage-service && .venv/bin/pytest tests/test_config.py -q
```

Expected: all pass. storage-service already defaults to 10, so its suite is unchanged.

- [ ] **Step 5: Write the failing test for enrichment's dead settings**

```python
# append to enrichment-service/tests/test_config.py
def test_no_dead_ollama_settings():
    from config import Settings
    fields = set(Settings.model_fields)
    assert "ollama_host" not in fields
    assert "ollama_model" not in fields
```

Run: `cd enrichment-service && .venv/bin/pytest tests/test_config.py -q` → FAIL.

- [ ] **Step 6: Remove the dead settings**

Delete these two lines from `enrichment-service/config.py`:

```python
    ollama_host: str = "ollama"
    ollama_model: str = "qwen2.5:14b"
```

Confirm nothing reads them before deleting:

```bash
grep -rn "ollama" enrichment-service --include="*.py" | grep -v '/\.venv/'
```

Expected: no hits outside `config.py` and the new test. If there are hits, stop — the settings are live and this step is wrong.

- [ ] **Step 7: Verify enrichment suite passes**

```bash
cd enrichment-service && .venv/bin/pytest -q
```

- [ ] **Step 8: Pin reporting-service requirements**

```bash
cat > reporting-service/requirements.txt <<'EOF'
fastapi==0.111.0
uvicorn[standard]==0.29.0
pydantic==2.7.1
pydantic-settings==2.2.1
httpx==0.27.0
pytest==8.2.0
pytest-asyncio==0.23.6
EOF
```

- [ ] **Step 9: Add `TOP_LEADS_COUNT` to the env files**

Append to both `.env.example` and `.env`:

```bash
# Number of top leads carried into summary.json and report.md
TOP_LEADS_COUNT=10
```

- [ ] **Step 10: Wire it through compose and delete the dead env**

In `docker-compose.yml`:
- `storage-service`: replace the hardcoded `- TOP_LEADS_COUNT=10` with `- TOP_LEADS_COUNT=${TOP_LEADS_COUNT:-10}`
- `reporting-service`: add `- TOP_LEADS_COUNT=${TOP_LEADS_COUNT:-10}`
- `enrichment-service`: delete these three lines — nothing reads them:

```yaml
      - OLLAMA_HOST=ollama
      - OLLAMA_PORT=11434
      - OLLAMA_MODEL=qwen2.5:14b
```

- [ ] **Step 11: Verify the resolved config agrees**

```bash
docker compose config | grep -c 'TOP_LEADS_COUNT: "10"'    # expect 2
docker compose config | grep -A20 'enrichment-service:' | grep -c OLLAMA   # expect 0
```

- [ ] **Step 12: Prove the pipeline output is unchanged**

```bash
docker compose up -d --build storage-service reporting-service
cp outputs/run_mock_test/summary.json /tmp/summary_before.json 2>/dev/null || true
curl -X POST http://localhost:8005/store/run -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
sleep 5
curl -X POST http://localhost:8006/report/run -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
sleep 5
python3 -c "import json;d=json.load(open('outputs/run_mock_test/summary.json'));print(len(d['top_leads']))"
docker compose down
```

Expected: `top_leads` has at most 10 entries (mock set has 6 records, so expect 6 — the point is the two services no longer disagree).

- [ ] **Step 13: Commit**

```bash
git add .env.example docker-compose.yml reporting-service enrichment-service storage-service
git commit -m "fix(config): single TOP_LEADS_COUNT, pin reporting deps, drop dead ollama env"
```

Note: `.env` is gitignored — the local edit is intentional and not committed. Say so in the commit body.

---

## Task 6: Test runner, CI, and Python 3.12 local venvs

**Files:**
- Create: `Makefile`
- Create: `.github/workflows/ci.yml`
- Delete/recreate: `config-service/.venv`, `enrichment-service/.venv`, `filtering-service/.venv`, `dedup-service/venv`, and any other service venv, on Python 3.12

**Interfaces:**
- Consumes: Task 2's `cd reporting-service && pytest` layout; Task 4's `/health` endpoints.
- Produces: `make test` (all 7 suites) and `make mock` (mock run) — the commands RUNBOOK will point at in Task 10.

- [ ] **Step 1: Show the drift**

```bash
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  v=$(ls -d $svc/.venv $svc/venv 2>/dev/null | head -1)
  echo -n "$svc: "; [ -n "$v" ] && $v/bin/python --version || echo "none"
done
grep -h '^FROM' */Dockerfile | sort -u
```

Expected: venvs report 3.14.x, Dockerfiles report `python:3.12-slim`. That gap is the bug.

- [ ] **Step 2: Rebuild every venv on 3.12**

`dedup-service` uses `venv/`, the others `.venv/` — standardize all on `.venv/`:

```bash
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  rm -rf $svc/.venv $svc/venv
  (cd $svc && uv venv --python 3.12 .venv && .venv/bin/pip install -q -r requirements.txt)
done
```

- [ ] **Step 3: Verify all 7 suites pass on 3.12**

```bash
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  echo "=== $svc"; (cd $svc && .venv/bin/pytest -q 2>&1 | tail -2)
done
```

Expected: every suite green. If a suite fails only on 3.12, report the failure with output before changing any pinned dependency — the pins are a global constraint.

- [ ] **Step 4: Write the Makefile**

```makefile
SERVICES := config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service
PY := python3.12

.PHONY: install test up down mock logs clean

install:
	@for s in $(SERVICES); do \
		echo "=== $$s"; \
		(cd $$s && uv venv --python 3.12 .venv && .venv/bin/pip install -q -r requirements.txt) || exit 1; \
	done

test:
	@fail=0; for s in $(SERVICES); do \
		echo "=== $$s"; \
		(cd $$s && .venv/bin/pytest -q) || fail=1; \
	done; exit $$fail

up:
	docker compose up -d --build

down:
	docker compose down

mock:
	curl -fsS -X POST http://localhost:8005/store/run  -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
	@sleep 5
	curl -fsS -X POST http://localhost:8006/report/run -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
	@sleep 5
	@cat outputs/run_mock_test/run_state.json

logs:
	docker compose logs -f --tail=100

clean:
	find . -type d -name __pycache__ -not -path "*/.venv/*" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -not -path "*/.venv/*" -exec rm -rf {} + 2>/dev/null || true
```

Tabs, not spaces, for the recipe lines — make will error out otherwise.

- [ ] **Step 5: Run it**

```bash
make test
```

Expected: all 7 suites listed, exit code 0. Verify with `echo $?`.

- [ ] **Step 6: Write the CI workflow**

```yaml
# .github/workflows/ci.yml
name: CI

on:
  push:
    branches: [main, develop]
  pull_request:

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        service:
          - config-service
          - scraping-service
          - enrichment-service
          - filtering-service
          - dedup-service
          - storage-service
          - reporting-service
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install dependencies
        working-directory: ${{ matrix.service }}
        run: pip install -r requirements.txt
      - name: Run tests
        working-directory: ${{ matrix.service }}
        run: pytest -q

  compose:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Validate compose file
        run: docker compose config >/dev/null
```

- [ ] **Step 7: Sanity-check the workflow locally**

```bash
python3 -c "import sys,json; import yaml" 2>/dev/null || pip install --quiet pyyaml
python3 -c "import yaml;d=yaml.safe_load(open('.github/workflows/ci.yml'));print(len(d['jobs']['test']['strategy']['matrix']['service']),'services')"
docker compose config >/dev/null && echo "compose job would pass"
```

Expected: `7 services`, compose OK.

- [ ] **Step 8: Commit**

```bash
git add Makefile .github/workflows/ci.yml
git commit -m "ci: add make targets and GitHub Actions running all 7 suites on py3.12"
```

---

## Task 7: `run_state.py` module + config-service wiring

**Files:**
- Create: `config-service/run_state.py`
- Create: `config-service/tests/test_run_state.py`
- Modify: `config-service/main.py`

**Interfaces:**
- Consumes: nothing.
- Produces — the exact API every later task copies and calls:
  - `STAGES: tuple[str, ...]` = `("config", "scraping", "enrichment", "filtering", "dedup", "storage", "reporting")`
  - `init_state(run_dir: Path | str, run_id: str) -> dict`
  - `start_stage(run_dir: Path | str, stage: str) -> dict`
  - `finish_stage(run_dir: Path | str, stage: str, counts: dict | None = None) -> dict`
  - `fail_stage(run_dir: Path | str, stage: str, error: object) -> dict`
  - `read_state(run_dir: Path | str) -> dict` — raises `FileNotFoundError` if absent
  - File shape written to `outputs/{run_id}/run_state.json`:

```json
{
  "run_id": "run_001",
  "status": "running",
  "current_stage": "scraping",
  "updated_at": "2026-08-20T12:00:00+00:00",
  "stages": {
    "config": {"status": "succeeded", "started_at": "...", "finished_at": "...", "counts": {}, "error": null}
  }
}
```

Stage `status` ∈ `pending | running | succeeded | failed`. Top-level `status` ∈ `running | succeeded | failed`; it becomes `succeeded` only when the `reporting` stage finishes, and `failed` the moment any stage fails.

- [ ] **Step 1: Write the failing tests**

```python
# config-service/tests/test_run_state.py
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
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd config-service && .venv/bin/pytest tests/test_run_state.py -q
```

Expected: collection error — `ModuleNotFoundError: No module named 'run_state'`.

- [ ] **Step 3: Write the module**

```python
# config-service/run_state.py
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
    except (FileNotFoundError, json.JSONDecodeError):
        return init_state(run_dir, run_id=Path(run_dir).name)
    for stage in STAGES:
        state.setdefault("stages", {}).setdefault(stage, _blank_stage())
    return state


def _stage(state: dict, stage: str) -> dict:
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage!r} (expected one of {', '.join(STAGES)})")
    return state["stages"][stage]


def start_stage(run_dir, stage: str) -> dict:
    state = _load(run_dir)
    _stage(state, stage).update(status="running", started_at=_now(), finished_at=None, error=None)
    state["current_stage"] = stage
    if state.get("status") != "failed":
        state["status"] = "running"
    return _commit(run_dir, state)


def finish_stage(run_dir, stage: str, counts: dict | None = None) -> dict:
    state = _load(run_dir)
    _stage(state, stage).update(
        status="succeeded", finished_at=_now(), counts=counts or {}, error=None
    )
    if stage == STAGES[-1] and state.get("status") != "failed":
        state["status"] = "succeeded"
    return _commit(run_dir, state)


def fail_stage(run_dir, stage: str, error: object) -> dict:
    state = _load(run_dir)
    _stage(state, stage).update(status="failed", finished_at=_now(), error=str(error))
    state["status"] = "failed"
    return _commit(run_dir, state)
```

- [ ] **Step 4: Verify the tests pass**

```bash
cd config-service && .venv/bin/pytest tests/test_run_state.py -q
```

Expected: 9 passed.

- [ ] **Step 5: Write the failing test for config-service wiring**

```python
# append to config-service/tests/test_main.py
import json

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_config_run_writes_run_state(tmp_path, monkeypatch):
    import main as m
    import run_state

    monkeypatch.setattr(m, "get_settings", lambda: m.Settings(output_base_path=str(tmp_path)))
    m.app.dependency_overrides[m.get_settings] = lambda: m.Settings(output_base_path=str(tmp_path))
    monkeypatch.setattr(m, "trigger_scraping_service", _noop_trigger)

    payload = json.loads(open("../inputs/run_config_example.json").read())
    payload["run_id"] = "run_state_test"

    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/config/run", json=payload)

    assert response.status_code == 202
    state = run_state.read_state(tmp_path / "run_state_test")
    assert state["stages"]["config"]["status"] == "succeeded"
    assert state["status"] == "running"
    m.app.dependency_overrides.clear()


async def _noop_trigger(**kwargs):
    return None


@pytest.mark.asyncio
async def test_status_endpoint_returns_state(tmp_path, monkeypatch):
    import main as m
    import run_state

    run_state.init_state(tmp_path / "run_abc", run_id="run_abc")
    m.app.dependency_overrides[m.get_settings] = lambda: m.Settings(output_base_path=str(tmp_path))

    transport = ASGITransport(app=m.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ok = await client.get("/config/status/run_abc")
        missing = await client.get("/config/status/nope")

    assert ok.status_code == 200
    assert ok.json()["run_id"] == "run_abc"
    assert missing.status_code == 404
    m.app.dependency_overrides.clear()
```

Run: `cd config-service && .venv/bin/pytest tests/test_main.py -q` → FAIL (404 on the status route, missing `run_state.json`).

- [ ] **Step 6: Wire config-service/main.py**

Add the import next to the existing ones:

```python
import run_state
```

In `config_run`, right after the successful `initialize_run(...)` call and before the trigger block:

```python
    run_dir = Path(settings.output_base_path) / payload.run_id
    run_state.init_state(run_dir, run_id=payload.run_id)
    run_state.start_stage(run_dir, "config")
    run_state.finish_stage(run_dir, "config", counts={"sources": len(payload.scraping.sources)})
```

That needs `from pathlib import Path` at the top if it is not already imported. Wrap the trigger failure so a dead downstream is visible in state:

```python
    try:
        await trigger_scraping_service(
            run_id=payload.run_id,
            url=settings.scraping_service_url,
            max_retries=settings.trigger_retry_count,
        )
    except TriggerError as e:
        run_state.fail_stage(run_dir, "scraping", f"trigger failed: {e}")
        return JSONResponse(status_code=503, content={"detail": str(e)})
```

Add the status endpoint after the `/health` route:

```python
@app.get("/config/status/{run_id}")
async def config_status(run_id: str, settings: Settings = Depends(get_settings)):
    run_dir = Path(settings.output_base_path) / run_id
    try:
        return run_state.read_state(run_dir)
    except FileNotFoundError:
        return JSONResponse(status_code=404, content={"detail": f"no state for run {run_id}"})
```

If `payload.scraping.sources` is not the actual attribute path on `RunConfig`, check `config-service/models/config.py` and use the real one — or pass `counts={}` rather than guessing.

- [ ] **Step 7: Verify**

```bash
cd config-service && .venv/bin/pytest -q
```

Expected: full suite green, including the two new tests.

- [ ] **Step 8: Commit**

```bash
git add config-service
git commit -m "feat(observability): add run_state module and wire config-service"
```

---

## Task 8: Propagate run_state to scraping, enrichment, filtering

**Files:**
- Create: `scraping-service/run_state.py`, `enrichment-service/run_state.py`, `filtering-service/run_state.py` (byte-identical copies)
- Create: `scraping-service/tests/test_run_state.py`, `enrichment-service/tests/test_run_state.py`, `filtering-service/tests/test_run_state.py` (copies of Task 7's test file)
- Modify: `scraping-service/main.py`, `enrichment-service/main.py`, `filtering-service/main.py`

**Interfaces:**
- Consumes: Task 7's `run_state` API and stage names.
- Produces: `run_state.json` stages `scraping`, `enrichment`, `filtering` populated with `counts` — `{"passed": N, "dropped": N}` for scraping and filtering, `{"enriched": N, "dropped": N}` for enrichment; and `GET /scrape/status/{run_id}`, `GET /enrich/status/{run_id}`, `GET /filter/status/{run_id}`.

- [ ] **Step 1: Copy module and tests into the three services**

```bash
for svc in scraping-service enrichment-service filtering-service; do
  cp config-service/run_state.py $svc/run_state.py
  cp config-service/tests/test_run_state.py $svc/tests/test_run_state.py
done
```

- [ ] **Step 2: Verify the copies pass unchanged**

```bash
for svc in scraping-service enrichment-service filtering-service; do
  echo "=== $svc"; (cd $svc && .venv/bin/pytest tests/test_run_state.py -q | tail -1)
done
md5sum */run_state.py | awk '{print $1}' | sort -u | wc -l   # expect 1
```

- [ ] **Step 3: Write the failing pipeline test for scraping-service**

```python
# scraping-service/tests/test_run_state_wiring.py
import json
from pathlib import Path

import pytest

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
    assert state["stages"]["scraping"]["error"]
```

Run: `cd scraping-service && .venv/bin/pytest tests/test_run_state_wiring.py -q` → FAIL (raises `FileNotFoundError` out of the task instead of recording it).

- [ ] **Step 4: Wire scraping-service/main.py**

Add `import run_state` to the imports. Then wrap the whole body of `_run_pipeline` — rename the existing body to a helper and make `_run_pipeline` the state-tracking shell:

```python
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
```

`_scrape` is the existing body, minus the trailing trigger block, returning counts:

```python
async def _scrape(run_id: str, run_dir: Path) -> dict:
    config_path = run_dir / "run_config.json"
    config = json.loads(config_path.read_text())
    # ... existing body unchanged, tracking two counters ...
    passed = 0
    dropped = 0
    # in the write branches: passed += 1 / dropped += 1
    return {"passed": passed, "dropped": dropped}
```

Do not alter any scraping logic while moving it — only add the two counters and the `return`.

- [ ] **Step 5: Add the status endpoint**

```python
@app.get("/scrape/status/{run_id}")
async def scrape_status(run_id: str):
    run_dir = Path(settings.output_base_path) / run_id
    try:
        return run_state.read_state(run_dir)
    except FileNotFoundError:
        return JSONResponse(status_code=404, content={"detail": f"no state for run {run_id}"})
```

Add `from fastapi.responses import JSONResponse` to the imports.

- [ ] **Step 6: Verify scraping-service**

```bash
cd scraping-service && .venv/bin/pytest -q
```

Expected: full suite green, including the new wiring test. Existing scraping tests must still pass untouched — if any broke, the body move changed behaviour and must be corrected.

- [ ] **Step 7: Repeat Steps 3–6 for enrichment-service**

Same shape. Stage `enrichment`, helper `_enrich`, counts `{"enriched": N, "dropped": N}`, endpoint `GET /enrich/status/{run_id}`, downstream failure marks the `filtering` stage failed:

```python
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

Wiring test (`enrichment-service/tests/test_run_state_wiring.py`) is Step 3's file with `main`'s stage name and `"run_broken"` reused:

```python
@pytest.mark.asyncio
async def test_pipeline_marks_stage_failed_when_config_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_broken"
    run_dir.mkdir()
    await m._run_pipeline("run_broken")
    state = run_state.read_state(run_dir)
    assert state["stages"]["enrichment"]["status"] == "failed"
    assert state["status"] == "failed"
```

- [ ] **Step 8: Repeat for filtering-service**

Stage `filtering`, helper `_filter`, counts `{"scored": N, "dropped": N}`, endpoint `GET /filter/status/{run_id}`, downstream failure marks `dedup` failed. Note filtering already swallows per-record scoring errors with `continue` — leave that behaviour alone, but add a third count `{"scored": N, "dropped": N, "errors": N}` so those silent skips finally show up somewhere.

- [ ] **Step 9: Verify all three suites**

```bash
for svc in scraping-service enrichment-service filtering-service; do
  echo "=== $svc"; (cd $svc && .venv/bin/pytest -q | tail -2)
done
```

- [ ] **Step 10: Commit**

```bash
git add scraping-service enrichment-service filtering-service
git commit -m "feat(observability): track run state in scraping, enrichment, filtering"
```

---

## Task 9: Propagate run_state to dedup, storage, reporting + end-to-end proof

**Files:**
- Create: `dedup-service/run_state.py`, `storage-service/run_state.py`, `reporting-service/run_state.py`
- Create: `dedup-service/tests/test_run_state.py`, `storage-service/tests/test_run_state.py`, `reporting-service/tests/test_run_state.py`
- Modify: `dedup-service/main.py`, `storage-service/main.py`, `reporting-service/main.py`

**Interfaces:**
- Consumes: Task 7's API; Task 8's wiring pattern.
- Produces: a `run_state.json` that reaches `"status": "succeeded"` after reporting finishes; `GET /dedup/status/{run_id}`, `GET /store/status/{run_id}`, `GET /report/status/{run_id}`.

- [ ] **Step 1: Copy module and tests**

```bash
for svc in dedup-service storage-service reporting-service; do
  cp config-service/run_state.py $svc/run_state.py
  cp config-service/tests/test_run_state.py $svc/tests/test_run_state.py
done
md5sum */run_state.py | awk '{print $1}' | sort -u | wc -l   # expect 1
```

- [ ] **Step 2: Verify the copies pass**

```bash
for svc in dedup-service storage-service reporting-service; do
  echo "=== $svc"; (cd $svc && .venv/bin/pytest tests/test_run_state.py -q | tail -1)
done
```

- [ ] **Step 3: Write the failing test for the terminal-success case**

```python
# reporting-service/tests/test_run_state_wiring.py
import json
from pathlib import Path

import pytest

import main as m
import run_state


def _seed(run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "summary.json").write_text(json.dumps({
        "pipeline_counts": {"stored": 2},
        "tier_distribution": {"HOT": {"count": 1}, "WARM": {"count": 1}, "COLD": {"count": 0}},
        "score_distribution": {"max": 0.91},
    }))
    run_state.init_state(run_dir, run_id=run_dir.name)


@pytest.mark.asyncio
async def test_reporting_success_closes_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_done"
    _seed(run_dir)
    await m._run_pipeline("run_done")
    state = run_state.read_state(run_dir)
    assert state["stages"]["reporting"]["status"] == "succeeded"
    assert state["status"] == "succeeded"


@pytest.mark.asyncio
async def test_reporting_missing_summary_fails_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(m.settings, "output_base_path", str(tmp_path))
    run_dir = tmp_path / "run_nosummary"
    run_dir.mkdir()
    await m._run_pipeline("run_nosummary")
    state = run_state.read_state(run_dir)
    assert state["stages"]["reporting"]["status"] == "failed"
    assert state["status"] == "failed"
```

Run: `cd reporting-service && .venv/bin/pytest tests/test_run_state_wiring.py -q` → FAIL.

- [ ] **Step 4: Wire reporting-service/main.py**

`import run_state`, `from fastapi.responses import JSONResponse`, then:

```python
async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    run_state.start_stage(run_dir, "reporting")

    try:
        summary = read_summary(run_dir)
    except FileNotFoundError as e:
        logger.error("summary.json missing for run %s — cannot generate report", run_id)
        run_state.fail_stage(run_dir, "reporting", f"summary.json missing: {e}")
        return

    try:
        # ... existing section rendering and report.md write, unchanged ...
        failed_sections = [name for name, ok in rendered if not ok]
    except Exception as e:
        logger.exception("Reporting failed for run %s", run_id)
        run_state.fail_stage(run_dir, "reporting", e)
        return

    run_state.finish_stage(run_dir, "reporting", counts={"failed_sections": len(failed_sections)})
```

Track `rendered` as a list of `(name, ok)` tuples inside the existing per-section `try/except` loop — the loop's tolerant behaviour (a broken section becomes a note in the report) stays exactly as it is; the count just makes it visible.

Status endpoint:

```python
@app.get("/report/status/{run_id}")
async def report_status(run_id: str):
    run_dir = Path(settings.output_base_path) / run_id
    try:
        return run_state.read_state(run_dir)
    except FileNotFoundError:
        return JSONResponse(status_code=404, content={"detail": f"no state for run {run_id}"})
```

- [ ] **Step 5: Verify reporting-service**

```bash
cd reporting-service && .venv/bin/pytest -q
```

- [ ] **Step 6: Wire dedup-service the same way**

Stage `dedup`, helper `_dedup`, counts `{"passed": N, "dropped": N}`, endpoint `GET /dedup/status/{run_id}`, downstream trigger failure marks `storage` failed. Keep `registry.save()` inside the helper so a mid-run crash never leaves a half-written registry marked succeeded.

Wiring test mirrors Task 8 Step 3 with stage `dedup` and a run folder missing `scored_records.jsonl`.

- [ ] **Step 7: Wire storage-service the same way**

Stage `storage`, helper `_store`, counts `{"stored": N, "dropped": N}`, endpoint `GET /store/status/{run_id}`, downstream trigger failure marks `reporting` failed.

- [ ] **Step 8: Verify all three suites, then all seven**

```bash
for svc in dedup-service storage-service reporting-service; do
  echo "=== $svc"; (cd $svc && .venv/bin/pytest -q | tail -2)
done
make test
```

Expected: `make test` exits 0.

- [ ] **Step 9: End-to-end proof on the mock run**

```bash
docker compose up -d --build storage-service reporting-service
rm -f outputs/run_mock_test/run_state.json
curl -fsS -X POST http://localhost:8005/store/run  -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
sleep 8
curl -fsS http://localhost:8006/report/status/run_mock_test | python3 -m json.tool
```

Expected: `stages.storage.status == "succeeded"` with a `stored` count, `stages.reporting.status == "succeeded"`, top-level `"status": "succeeded"`.

- [ ] **Step 10: Prove the failure path is visible**

```bash
curl -fsS -X POST http://localhost:8005/store/run -H "Content-Type: application/json" -d '{"run_id":"run_does_not_exist"}'
sleep 3
curl -s http://localhost:8005/store/status/run_does_not_exist | python3 -m json.tool
docker compose down
```

Expected: HTTP 202 from the trigger (unchanged contract), then a state file showing `stages.storage.status == "failed"` with the error text — the exact case that was previously invisible.

- [ ] **Step 11: Confirm no business-logic drift**

```bash
git diff --stat develop -- '*/scoring/*' '*/hard_filter.py' '*/summarizer.py' '*/flattener.py' '*/registry.py'
```

Expected: empty. If any of those files changed, revert the change — the constraint is no business-logic edits.

- [ ] **Step 12: Commit**

```bash
git add dedup-service storage-service reporting-service
git commit -m "feat(observability): track run state in dedup, storage, reporting"
```

---

## Task 10: Document it and close the branch

**Files:**
- Modify: `RUNBOOK.md`
- Modify: `docs/project_overall.md` (file-flow listing + project structure tree)

**Interfaces:**
- Consumes: everything above.
- Produces: docs that match the repo, and a merged `develop`.

- [ ] **Step 1: Add `run_state.json` to the output listings**

In `RUNBOOK.md` under "File Outputs", and in `docs/project_overall.md` under the project-structure tree and file-flow section, add the line:

```
├── run_state.json           ← per-stage status, counts, and errors
```

- [ ] **Step 2: Add a "Check run status" section to RUNBOOK.md**

Insert after the "Trigger API" section:

````markdown
## Run Status

Every service exposes `GET /{service}/status/{run_id}`, all reading the same
`outputs/{run_id}/run_state.json`:

```bash
curl -s http://localhost:8000/config/status/run_001 | python3 -m json.tool
```

```json
{
  "run_id": "run_001",
  "status": "failed",
  "current_stage": "filtering",
  "stages": {
    "scraping":  {"status": "succeeded", "counts": {"passed": 42, "dropped": 7}},
    "filtering": {"status": "failed", "error": "llm timeout after 3 retries"}
  }
}
```

Top-level `status` is `running` until the reporting stage finishes (`succeeded`),
or `failed` the moment any stage fails. Triggers still return `202` immediately —
the state file is where you find out whether the work behind that `202` worked.
````

- [ ] **Step 3: Replace the hand-rolled test loop with the Makefile**

In RUNBOOK's "Mode C: Local Development", replace the `for svc in ...` block and the `cd reporting-service && pytest ../tests -q` line with:

````markdown
### Run tests for all services

```bash
make test
```

### Set up all local venvs (Python 3.12, matching the containers)

```bash
make install
```
````

- [ ] **Step 4: Document the ollama profile and healthchecks**

In RUNBOOK "Mode A", replace the manual pull step with:

````markdown
### 2. Pull the LLM (first run only — Ollama users only)

```bash
docker compose --profile ollama up -d ollama-init
docker compose logs -f ollama-init      # watch the pull finish
```

Skip entirely when `LLM_PROVIDER=openai`.

Services now wait for healthy dependencies before starting, so
`docker compose up` no longer races ollama's startup.
````

Also update the Troubleshooting row `Connection refused to Ollama` — the fix is now `docker compose ps` showing `(healthy)`, plus checking `ollama-init` completed.

- [ ] **Step 5: Verify the docs match reality**

```bash
grep -n 'run_state.json' RUNBOOK.md docs/project_overall.md
grep -n 'make test\|make install' RUNBOOK.md
grep -rn 'pytest ../tests' RUNBOOK.md    # expect no hits
grep -c 'h4ckf0r0day' docker-compose.yml RUNBOOK.md docs/*.md   # expect 0 everywhere
```

- [ ] **Step 6: Full verification sweep before merge**

```bash
make test                    # all 7 suites green
docker compose config >/dev/null && echo compose OK
git ls-files | wc -l         # ~235 (217 pre-existing + this plan's new files), not 4234
md5sum */run_state.py | awk '{print $1}' | sort -u | wc -l    # expect 1
git diff --stat develop -- '*/scoring/*' '*/hard_filter.py' '*/summarizer.py'   # expect empty
```

- [ ] **Step 7: Commit and merge**

```bash
git add RUNBOOK.md docs/project_overall.md
git commit -m "docs: document run status, make targets, healthchecks, ollama profile"
git checkout develop
git merge --no-ff chore/repo-hardening -m "merge: repo and runtime hardening"
```

---

## Self-Review Notes

- **Findings coverage:** finding 1 → Task 1; 2 → Task 2; 3 → Task 3; 4 → Task 4; 5 → Task 5; 6 → Task 6; 7 → Tasks 7–10. All seven covered.
- **Known verification-dependent steps:** Task 3 Step 4 (obscura CDP path) and Task 7 Step 6 (`payload.scraping.sources` attribute path) both tell the implementer what to check and what to do if the guess is wrong, rather than assuming.
- **API consistency:** `init_state` / `start_stage` / `finish_stage` / `fail_stage` / `read_state` / `STAGES` are used with identical names and signatures in Tasks 7, 8, 9, and 10. Stage keys `config|scraping|enrichment|filtering|dedup|storage|reporting` are used identically throughout, and match the endpoint prefixes already in use (`/scrape`, `/enrich`, `/filter`, `/dedup`, `/store`, `/report`) without renaming any existing route.
- **Ordering rationale:** git hygiene runs first so every later `git add` is clean; the test relocation runs before the Makefile/CI that invoke it; `/health` lands with the compose healthchecks that consume it; `run_state` lands last because it is the only task that touches service code paths.
