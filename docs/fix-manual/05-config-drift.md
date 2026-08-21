# 05 — Configuration drift: one concept, three different truths

**Pain rank:** 5 of 7 · **Effort:** ~45 min · **Risk:** low · **Touches:** `docker-compose.yml`, `.env`, `.env.example`, `reporting-service/config.py`, `reporting-service/requirements.txt`, `enrichment-service/config.py`, `enrichment-service/tests/test_config.py`, `tests/test_config.py`

## The Issue

Three unrelated pieces of configuration rot, all in the same blast radius.

**Drift 1 — `TOP_LEADS_COUNT` has two different values in one run.**

`docker-compose.yml:109` hardcodes it on storage-service only:

```
100 │   storage-service:
...
106 │     environment:
107 │       - REPORTING_SERVICE_URL=http://reporting-service:8006
108 │       - OUTPUT_BASE_PATH=/app/outputs
109 │       - TOP_LEADS_COUNT=10
110 │       - LOG_LEVEL=INFO
```

reporting-service gets no such variable at all (`docker-compose.yml:112-120`), so it falls back to its own default — `reporting-service/config.py:6`:

```
 4 │ class Settings(BaseSettings):
 5 │     output_base_path: str = "./outputs"
 6 │     top_leads_count: int = 15
 7 │     log_level: str = "INFO"
```

Both values are live and both are consumed. storage-service passes it into the summary builder (`storage-service/main.py:58` → `storage-service/summarizer.py:111`, `"top_leads": top_leads[:top_leads_count]`); reporting-service passes it into the report table (`reporting-service/main.py:43`, `leads = read_top_leads(run_dir, count=settings.top_leads_count)`). One pipeline, 10 leads in `summary.json`, up to 15 rows in `report.md`.

Verify with plain python — no venv needed:

```bash
cd /path/to/prospectingBot
python3 -c "import sys; sys.path.insert(0,'reporting-service'); from config import Settings; print(Settings().top_leads_count)"
python3 -c "import sys; sys.path.insert(0,'storage-service');   from config import Settings; print(Settings().top_leads_count)"
```

Expected: `15` then `10`.

**Drift 2 — dead `OLLAMA_*` config on enrichment-service.**

Compose passes three variables (`docker-compose.yml:51-53`):

```
 48 │     environment:
 49 │       - OBSCURA_HOST=obscura
 50 │       - OBSCURA_PORT=9222
 51 │       - OLLAMA_HOST=ollama
 52 │       - OLLAMA_PORT=11434
 53 │       - OLLAMA_MODEL=qwen2.5:14b
```

and `enrichment-service/config.py:11-12` declares two of them:

```
 11 │     ollama_host: str = "ollama"
 12 │     ollama_model: str = "qwen2.5:14b"
```

enrichment-service contains **no LLM code whatsoever**. Its enrichment is HTTP API clients only (`clients/apollo.py`, `clients/gupy.py`, `clients/hunter.py`, `clients/receita_federal.py`, `clients/wappalyzer.py`). Nothing reads either setting. Note the asymmetry: compose ships `OLLAMA_PORT` but `config.py` never declares an `ollama_port` field, so that variable is not even reachable through `Settings`. enrichment-service also `depends_on: ollama` (`docker-compose.yml:61-63`), forcing an unused model server to start before it.

**Drift 3 — `reporting-service/requirements.txt` is fully unpinned.**

```
1 │ fastapi
2 │ uvicorn[standard]
3 │ pydantic
4 │ pydantic-settings
5 │ httpx
6 │ pytest
7 │ pytest-asyncio
```

Every one of the six sibling services pins exact versions. `storage-service/requirements.txt`:

```
1 │ fastapi==0.111.0
2 │ uvicorn[standard]==0.29.0
3 │ pydantic==2.7.1
4 │ pydantic-settings==2.2.1
5 │ httpx==0.27.0
6 │ pytest==8.2.0
7 │ pytest-asyncio==0.23.6
```

`reporting-service/Dockerfile:4` is `RUN pip install --no-cache-dir -r requirements.txt` with no lockfile, so every rebuild of reporting-service resolves whatever is newest on PyPI that day.

## Why It Hurts

- **The `TOP_LEADS_COUNT` split is a silent data inconsistency, not a crash.** `summary.json` and `report.md` describe the same run and disagree about how many "top leads" there are. Anyone reconciling the two artifacts loses time to a bug that does not exist.
- **Tuning the knob does nothing.** An operator who sets `TOP_LEADS_COUNT=25` in `.env` today changes nothing at all: compose hardcodes `10` on storage-service and never forwards the variable to reporting-service. The documented knob (`docs/S06_storage.md:305`, `docs/S07_reporting.md:241`) is inert.
- **The docs already encode the drift.** `docs/S06_storage.md:305` documents the default as `10`; `docs/S07_reporting.md:158` and `:241` document it as `15`. There is no single source of truth to point a new operator at.
- **Dead `OLLAMA_*` config is a false lead during debugging.** Someone chasing an enrichment failure sees `OLLAMA_HOST` in the container env, checks the ollama service, and burns an hour on a dependency that no code path touches. It also makes `depends_on: ollama` look load-bearing.
- **Unpinned reporting deps mean the last service in the pipeline is the least reproducible.** A `pydantic` 3.x release breaks reporting-service on the next `--build` while the other six keep working, and the diff that "caused" it will be unrelated.

## Before You Start

Read-only reconnaissance and environment prep. Nothing here changes the repo.

1. **Know where reporting-service's tests actually live.** They are **not** in `reporting-service/tests/`. reporting-service has no `tests/` directory; its suite sits at the repo root in `tests/`, which reaches into the service via an explicit `sys.path` insert (`tests/test_config.py:1-3`). Confirm:

```bash
cd /path/to/prospectingBot
ls reporting-service/          # no tests/ entry
ls tests/                      # test_config.py test_main.py test_reader.py test_sections/
head -5 tests/test_config.py
```

Expected: `reporting-service/` lists `config.py Dockerfile main.py reader.py requirements.txt sections/` and no `tests/`; `head` shows the `sys.path.insert(...  / "reporting-service")` line.

2. **Confirm the current resolved compose state.**

```bash
docker compose config 2>/dev/null | grep -n 'TOP_LEADS_COUNT\|OLLAMA'
```

Expected: exactly one `TOP_LEADS_COUNT: "10"` line, and three `OLLAMA_*` blocks (scraping-service, enrichment-service, filtering-service). Only the enrichment-service block is dead — scraping-service and filtering-service both have real LLM code paths, so **do not touch their `OLLAMA_*` lines.**

3. **Have `uv` and Python 3.12 available.** The containers are `python:3.12-slim` (`reporting-service/Dockerfile:1`), so test against 3.12.

```bash
uv --version && python3.12 --version
```

Expected: a `uv 0.x` line and `Python 3.12.x`.

4. **Snapshot the mock run output for the before/after comparison.**

```bash
cd /path/to/prospectingBot
python3 -c "import json; d=json.load(open('outputs/run_mock_test/summary.json')); print('top_leads:', len(d['top_leads']), 'counts:', d['pipeline_counts'])"
cp outputs/run_mock_test/summary.json /tmp/summary_before.json
```

Expected: `top_leads: 4 counts: {'scraped': 6, 'enriched': 5, 'scored': 4, 'deduped': 3, 'stored': 3}`.

5. **Know that `.env` is gitignored** (`.gitignore` line 5). You will edit it, and that edit is local-only — it must never appear in the commit.

## Steps

### Step 1 — Pin reporting-service's requirements

Do this first: the test venv in Step 2 has to be reproducible, and installing from an unpinned file would pull today's latest `pydantic` into it. Use the sibling pins verbatim — these versions are frozen for this fix; do not upgrade anything.

```bash
cd /path/to/prospectingBot
cat > reporting-service/requirements.txt <<'EOF'
fastapi==0.111.0
uvicorn[standard]==0.29.0
pydantic==2.7.1
pydantic-settings==2.2.1
httpx==0.27.0
pytest==8.2.0
pytest-asyncio==0.23.6
EOF
diff reporting-service/requirements.txt storage-service/requirements.txt && echo "IDENTICAL TO SIBLING"
```

Expected: no diff output, then `IDENTICAL TO SIBLING`.

### Step 2 — Build the two test venvs on Python 3.12

reporting-service's suite lives at the repo root, so its venv goes at the repo root. enrichment-service's suite is in-service, so its venv goes in the service directory.

```bash
cd /path/to/prospectingBot
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r reporting-service/requirements.txt

uv venv --python 3.12 enrichment-service/.venv
uv pip install --python enrichment-service/.venv/bin/python -r enrichment-service/requirements.txt

.venv/bin/python -c "import pydantic_settings; print('reporting env:', pydantic_settings.__version__)"
enrichment-service/.venv/bin/python -c "import pydantic_settings; print('enrichment env:', pydantic_settings.__version__)"
```

Expected: `reporting env: 2.2.1` and `enrichment env: 2.2.1`.

### Step 3 — Write the failing test for the reporting default

`tests/test_config.py` currently reads, in full:

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))

from config import Settings


def test_settings_defaults():
    s = Settings()
    assert s.top_leads_count == 15
    assert s.output_base_path == "./outputs"
```

Line 10 — `assert s.top_leads_count == 15` — is the assertion that encodes the drift. Replace the test body and add an env-override test:

```diff
--- a/tests/test_config.py
+++ b/tests/test_config.py
@@ -6,6 +6,11 @@ from config import Settings
 
 
 def test_settings_defaults():
     s = Settings()
-    assert s.top_leads_count == 15
+    assert s.top_leads_count == 10
     assert s.output_base_path == "./outputs"
+
+
+def test_top_leads_count_from_env(monkeypatch):
+    monkeypatch.setenv("TOP_LEADS_COUNT", "25")
+    assert Settings().top_leads_count == 25
```

Expected: `tests/test_config.py` grows from 11 to 16 lines and contains `== 10`, no `== 15`. Verify with `grep -n 'top_leads_count' tests/test_config.py`.

### Step 4 — Run it and watch it fail

```bash
cd /path/to/prospectingBot
.venv/bin/pytest tests/test_config.py -q
```

Expected: 1 failed, 1 passed. The failure is the default assertion:

```
=================================== FAILURES ===================================
_____________________________ test_settings_defaults ______________________________

    def test_settings_defaults():
        s = Settings()
>       assert s.top_leads_count == 10
E       assert 15 == 10
E        +  where 15 = Settings(output_base_path='./outputs', top_leads_count=15, log_level='INFO').top_leads_count

tests/test_config.py:10: AssertionError
=========================== short test summary info ============================
FAILED tests/test_config.py::test_settings_defaults - assert 15 == 10
1 failed, 1 passed in 0.2s
```

`test_top_leads_count_from_env` passes already — pydantic-settings reads the environment regardless of the default. That is the point: the default is the only thing wrong.

### Step 5 — Change the reporting default to 10

One line in `reporting-service/config.py`:

```diff
--- a/reporting-service/config.py
+++ b/reporting-service/config.py
@@ -3,7 +3,7 @@ from pydantic_settings import BaseSettings
 
 class Settings(BaseSettings):
     output_base_path: str = "./outputs"
-    top_leads_count: int = 15
+    top_leads_count: int = 10
     log_level: str = "INFO"
 
     model_config = {"env_file": ".env"}
```

Expected: `grep -n top_leads_count reporting-service/config.py` prints `6:    top_leads_count: int = 10`.

### Step 6 — Confirm green, and that storage-service is untouched

```bash
cd /path/to/prospectingBot
.venv/bin/pytest tests/test_config.py -q
python3 -c "import sys; sys.path.insert(0,'reporting-service'); from config import Settings; print('reporting:', Settings().top_leads_count)"
python3 -c "import sys; sys.path.insert(0,'storage-service');   from config import Settings; print('storage:  ', Settings().top_leads_count)"
```

Expected: `2 passed`, then `reporting: 10` and `storage:   10`. storage-service's default was already `10` (`storage-service/config.py:6`) and its own test already asserts it (`storage-service/tests/test_config.py:6`, `assert s.top_leads_count == 10`) — no change there.

### Step 7 — Write the failing test for the dead ollama settings

Append to `enrichment-service/tests/test_config.py`, whose current full contents are:

```python
# tests/test_config.py
from config import Settings

def test_settings_defaults():
    s = Settings()
    assert s.job_timeout_seconds == 15
    assert s.filtering_service_url == "http://filtering-service:8003"
    assert s.apollo_api_key == ""
    assert s.hunter_api_key == ""
    assert s.builtwith_api_key == ""
```

Add:

```diff
--- a/enrichment-service/tests/test_config.py
+++ b/enrichment-service/tests/test_config.py
@@ -8,3 +8,10 @@ def test_settings_defaults():
     assert s.apollo_api_key == ""
     assert s.hunter_api_key == ""
     assert s.builtwith_api_key == ""
+
+
+def test_no_dead_ollama_settings():
+    fields = set(Settings.model_fields)
+    assert "ollama_host" not in fields
+    assert "ollama_model" not in fields
```

Expected: the file grows from 10 to 17 lines. Then run it:

```bash
cd /path/to/prospectingBot/enrichment-service
.venv/bin/pytest tests/test_config.py -q
```

Expected: 1 failed, 1 passed:

```
=================================== FAILURES ===================================
__________________________ test_no_dead_ollama_settings ___________________________

    def test_no_dead_ollama_settings():
        fields = set(Settings.model_fields)
>       assert "ollama_host" not in fields
E       AssertionError: assert 'ollama_host' not in {'apollo_api_key', 'builtwith_api_key', ...'ollama_host', 'ollama_model', ...}

tests/test_config.py:15: AssertionError
=========================== short test summary info ============================
FAILED tests/test_config.py::test_no_dead_ollama_settings - AssertionError: assert 'ollama_host' not in {...}
1 failed, 1 passed in 0.2s
```

### Step 8 — Prove nothing reads them, then delete them

**Prove first.** This grep is the gate for the whole step — if it returns anything outside `config.py` and the test you just wrote, stop and do not delete.

```bash
cd /path/to/prospectingBot
grep -rn "ollama" enrichment-service --include="*.py" | grep -v '/\.venv/'
grep -rniI "ollama" enrichment-service | grep -v '/\.venv/'
```

Expected: both commands return exactly two lines —

```
enrichment-service/config.py:11:    ollama_host: str = "ollama"
enrichment-service/config.py:12:    ollama_model: str = "qwen2.5:14b"
```

Nothing else in the service mentions ollama at any case, in any file type. The `--include="*.py"` grep and the all-files `-I` grep agree, so there is no YAML, Dockerfile, or markdown reader either. The settings are declared and never read.

Now delete the two lines:

```diff
--- a/enrichment-service/config.py
+++ b/enrichment-service/config.py
@@ -8,8 +8,6 @@ class Settings(BaseSettings):
     builtwith_api_key: str = ""
     obscura_host: str = "obscura"
     obscura_port: int = 9222
-    ollama_host: str = "ollama"
-    ollama_model: str = "qwen2.5:14b"
     job_timeout_seconds: int = 15
     filtering_service_url: str = "http://filtering-service:8003"
     log_level: str = "INFO"
```

Leave `obscura_host` / `obscura_port` alone — enrichment-service uses Playwright (`enrichment-service/requirements.txt:5`, `playwright==1.44.0`) and those are live.

Expected: `enrichment-service/config.py` drops from 20 to 18 lines; the grep above now returns nothing from `config.py`.

### Step 9 — Confirm the enrichment suite is green

```bash
cd /path/to/prospectingBot/enrichment-service
.venv/bin/pytest -q
```

Expected: all tests pass, including `test_no_dead_ollama_settings`. Nothing in the service imported the deleted fields, so no other test moves.

### Step 10 — Add `TOP_LEADS_COUNT` to the env files

`.env.example` is tracked; `.env` is gitignored (`.gitignore` line 5). Both need the variable — `.env.example` so a fresh clone knows the knob exists, `.env` so your local runs actually carry it.

```bash
cd /path/to/prospectingBot
cat >> .env.example <<'EOF'

# Number of top leads carried into summary.json and the report table.
# Read by BOTH storage-service and reporting-service — keep it single-valued.
TOP_LEADS_COUNT=10
EOF

# .env is gitignored; create it from the example if you do not have one yet
[ -f .env ] || cp .env.example .env
grep -q '^TOP_LEADS_COUNT=' .env || printf '\nTOP_LEADS_COUNT=10\n' >> .env

tail -4 .env.example && grep -n '^TOP_LEADS_COUNT=' .env
```

Expected: the three appended lines at the end of `.env.example`, and one `TOP_LEADS_COUNT=10` line in `.env`. The `grep -q` guard makes the `.env` append idempotent — re-running this step will not duplicate the line.

### Step 11 — Wire compose: one variable into both consumers, dead env out

Three edits in `docker-compose.yml`. Enrichment's `OLLAMA_*` lines go (they are dead per Step 8); storage's hardcode becomes a substitution; reporting finally receives the variable.

```diff
--- a/docker-compose.yml
+++ b/docker-compose.yml
@@ -46,9 +46,6 @@ services:
     volumes:
       - "./outputs:/app/outputs"
     environment:
       - OBSCURA_HOST=obscura
       - OBSCURA_PORT=9222
-      - OLLAMA_HOST=ollama
-      - OLLAMA_PORT=11434
-      - OLLAMA_MODEL=qwen2.5:14b
       - APOLLO_API_KEY=${APOLLO_API_KEY}
       - HUNTER_API_KEY=${HUNTER_API_KEY}
       - BUILTWITH_API_KEY=${BUILTWITH_API_KEY}
@@ -105,7 +102,7 @@ services:
     environment:
       - REPORTING_SERVICE_URL=http://reporting-service:8006
       - OUTPUT_BASE_PATH=/app/outputs
-      - TOP_LEADS_COUNT=10
+      - TOP_LEADS_COUNT=${TOP_LEADS_COUNT:-10}
       - LOG_LEVEL=INFO
 
   reporting-service:
@@ -116,4 +113,5 @@ services:
       - "./outputs:/app/outputs"
     environment:
       - OUTPUT_BASE_PATH=/app/outputs
+      - TOP_LEADS_COUNT=${TOP_LEADS_COUNT:-10}
       - LOG_LEVEL=INFO
```

`${TOP_LEADS_COUNT:-10}` matches the `config.py` default in both services, so a clone with no `.env` behaves identically to one that has the variable set.

Leave `depends_on: [obscura, ollama]` on enrichment-service (`docker-compose.yml:61-63`) alone in this fix — removing a `depends_on` changes startup ordering, which is a runtime behaviour change, not config hygiene. See Notes.

Expected: the file is 134 lines (down from 136 — three deletions, one addition, one in-place substitution). Confirm with `wc -l docker-compose.yml`.

### Step 12 — Verify the resolved compose config agrees

This is the load-bearing proof: both services receive the same resolved value, and enrichment carries no ollama env.

```bash
cd /path/to/prospectingBot
docker compose config 2>/dev/null | grep -c 'TOP_LEADS_COUNT: "10"'
docker compose config 2>/dev/null | grep -n 'TOP_LEADS_COUNT'
docker compose config 2>/dev/null | sed -n '/^  enrichment-service:/,/^  filtering-service:/p' | grep -c OLLAMA
docker compose config 2>/dev/null | grep -c OLLAMA
```

Expected, in order: `2`; two numbered lines, one under `reporting-service:` and one under `storage-service:`; `0`; `6` (three `OLLAMA_*` each still on scraping-service and filtering-service, which legitimately use them).

Then prove the substitution actually reads `.env`:

```bash
TOP_LEADS_COUNT=25 docker compose config 2>/dev/null | grep -c 'TOP_LEADS_COUNT: "25"'
```

Expected: `2`. Before this fix that command returns `0` — storage-service was hardcoded and reporting-service got nothing.

## Verification

Run all of it from the repo root, in order.

**1. Both test suites green.**

```bash
cd /path/to/prospectingBot
.venv/bin/pytest tests/ -q
cd enrichment-service && .venv/bin/pytest -q && cd ..
```

Expected: no failures in either. `tests/test_config.py` now has 2 passing tests; `enrichment-service/tests/test_config.py` has 2.

**2. The two services agree, at the code level.**

```bash
python3 -c "import sys; sys.path.insert(0,'reporting-service'); from config import Settings; print('reporting:', Settings().top_leads_count)"
python3 -c "import sys; sys.path.insert(0,'storage-service');   from config import Settings; print('storage:  ', Settings().top_leads_count)"
TOP_LEADS_COUNT=25 python3 -c "import sys; sys.path.insert(0,'reporting-service'); from config import Settings; print('reporting override:', Settings().top_leads_count)"
TOP_LEADS_COUNT=25 python3 -c "import sys; sys.path.insert(0,'storage-service');   from config import Settings; print('storage override:  ', Settings().top_leads_count)"
```

Expected: `10`, `10`, `25`, `25`. Both defaults and both overrides now move together.

**3. Both containers receive the same value.** This, not the mock run, is the real proof of the fix:

```bash
docker compose config 2>/dev/null | grep -c 'TOP_LEADS_COUNT: "10"'   # expect 2
docker compose config 2>/dev/null | grep -c OLLAMA                     # expect 6
docker compose config 2>/dev/null | sed -n '/^  enrichment-service:/,/^  filtering-service:/p' | grep -c OLLAMA   # expect 0
```

**4. reporting-service still builds with its new pins.**

```bash
docker compose build reporting-service
```

Expected: build succeeds, and the pip step logs `Successfully installed ... fastapi-0.111.0 ... pydantic-2.7.1 pydantic-settings-2.2.1 ...`. Those exact versions in the log are the whole point of Step 1.

**5. Pipeline output shape is unchanged.** Re-run the storage → reporting tail of the pipeline over the existing mock run and compare `summary.json`.

```bash
cd /path/to/prospectingBot
cp outputs/run_mock_test/summary.json /tmp/summary_before.json
docker compose up -d --build storage-service reporting-service
sleep 5
curl -sS -X POST http://localhost:8005/store/run -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
sleep 5
curl -sS -X POST http://localhost:8006/report/run -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
sleep 5
python3 -c "
import json
before = json.load(open('/tmp/summary_before.json'))
after  = json.load(open('outputs/run_mock_test/summary.json'))
print('top_leads before/after:', len(before['top_leads']), '/', len(after['top_leads']))
print('pipeline_counts identical:', before['pipeline_counts'] == after['pipeline_counts'])
print('keys identical:', list(before.keys()) == list(after.keys()))
"
docker compose down
```

Expected:

```
top_leads before/after: 4 / 4
pipeline_counts identical: True
keys identical: True
```

**This mock run cannot distinguish 10 from 15, and you must not read it as if it could.** The mock set is tiny: `pipeline_counts` is `{'scraped': 6, 'enriched': 5, 'scored': 4, 'deduped': 3, 'stored': 3}`, and `outputs/run_mock_test/leads.csv` holds 4 data rows. Both `top_leads[:10]` and `top_leads[:15]` slice the same 4 records, and `read_top_leads(run_dir, count=N)` (`reporting-service/reader.py:19`) returns the same 4 rows for either N. The mock run proves only that **nothing regressed** — the artifact shape, key set, and counts are byte-for-byte equivalent. The actual proof that the drift is gone is checks 2 and 3: the two services now read one variable, from one place, with one default.

**6. `.env` is not staged.**

```bash
git status --short
```

Expected: `.env` does not appear at all (it is gitignored). Modified paths should be exactly `.env.example`, `docker-compose.yml`, `enrichment-service/config.py`, `enrichment-service/tests/test_config.py`, `reporting-service/config.py`, `reporting-service/requirements.txt`, `tests/test_config.py`.

## Rollback

Every change is config or a one-line default; nothing has state or migrations.

Full revert of the tracked files:

```bash
cd /path/to/prospectingBot
git checkout -- .env.example docker-compose.yml \
  enrichment-service/config.py enrichment-service/tests/test_config.py \
  reporting-service/config.py reporting-service/requirements.txt \
  tests/test_config.py
docker compose build reporting-service    # restore the old unpinned resolution
```

`.env` is untracked, so `git checkout` will not touch it. Remove the line by hand if you want the pre-fix state exactly:

```bash
sed -i '/^TOP_LEADS_COUNT=/d' .env
```

Partial rollbacks, if only one piece misbehaves:

- **Only the pins are a problem** (a pinned version conflicts with something local): restore just `git checkout -- reporting-service/requirements.txt`. The other two drifts are independent.
- **You need `OLLAMA_*` back on enrichment** (i.e. you are adding LLM code there): re-add them to `docker-compose.yml` *and* declare the fields in `config.py` — including `ollama_port`, which was never declared and so was never actually usable. Delete `test_no_dead_ollama_settings`.
- **The report needs more rows than the summary again**: that is a product decision, not a rollback. Do not reintroduce two defaults — add a second, distinctly named variable (e.g. `REPORT_TABLE_ROWS`) so the two numbers are visibly two concepts.

The venvs from Step 2 are disposable: `rm -rf .venv enrichment-service/.venv`.

## Notes & Gotchas

- **The plan's file path for the reporting test is wrong.** `docs/superpowers/plans/2026-08-20-repo-hardening.md:531` says to edit `reporting-service/tests/test_config.py`. That file does not exist — reporting-service has no `tests/` directory at all. The suite is at the repo root in `tests/`, and `tests/test_config.py:1-3` reaches into the service with `sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))`. Relocating it into the service is a separate fix; this one edits it where it lives.
- **Confirmed: nothing reads the enrichment ollama settings.** Two independent greps (`--include="*.py"` and an all-files `-I` sweep, both excluding `.venv`) return only the two declarations in `config.py:11-12`. enrichment-service has no LLM client, no prompt, no model call — its `clients/` directory is Apollo, Gupy, Hunter, Receita Federal, and Wappalyzer, all plain HTTP. Deletion is safe.
- **`OLLAMA_PORT` was never even reachable.** Compose passed it to enrichment-service, but `config.py` declared no `ollama_port` field, so `Settings` silently ignored it. Verify with `python3 -c "import sys; sys.path.insert(0,'enrichment-service'); from config import Settings; print('ollama_port' in Settings.model_fields)"` — prints `False` before the fix. One of the three variables was dead in two different ways at once.
- **Do not touch scraping-service or filtering-service `OLLAMA_*`.** `docker-compose.yml:30-32` and `:76-78` look identical to the enrichment block but are live — both services have real LLM code paths and also carry the `LLM_PROVIDER` / `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` set. Only enrichment's copy is dead.
- **Observation, out of scope: `enrichment-service/config.py` uses the legacy settings API.** Lines 17-18 are the pydantic v1-style inner class:

  ```python
      class Config:
          env_file = ".env"
  ```

  while `storage-service/config.py:10` and `reporting-service/config.py:9` both use pydantic-settings v2's `model_config = {"env_file": ".env"}`. It still works under `pydantic-settings==2.2.1` (deprecated, not removed), so it is not part of this fix. Normalizing it is a one-line change worth doing on its own, with the enrichment suite as the guard.

- **Observation, out of scope: `.env.example` line 1 is malformed.** It reads `ss Set to "openai" for external APIs (OpenAI, Groq, Together, etc.)` — a comment that lost its `#` (and picked up a stray `ss`). Docker Compose tolerates it today, but it is a broken line in the file every new clone copies. Leave it for the env/onboarding fix; do not silently repair it here or your diff stops being reviewable as a config-drift fix.
- **Observation, out of scope: enrichment-service still `depends_on: ollama`.** `docker-compose.yml:61-63` forces the ollama container to start before an enrichment-service that never calls it. Dropping it is correct but changes startup ordering, so it belongs with the compose/healthcheck work, not here.
- **The docs still carry the old number.** `docs/S07_reporting.md:158` ("default: 15") and `:241` (table row `| TOP_LEADS_COUNT | 15 |`) contradict the new default; `docs/S06_storage.md:305` already says `10` and is now correct. Fixing the two S07 lines is a doc change outside this fix's file list — note it so the next person does not rediscover the drift from the docs.
- **Pins are frozen.** `fastapi==0.111.0`, `uvicorn[standard]==0.29.0`, `pydantic==2.7.1`, `pydantic-settings==2.2.1`, `httpx==0.27.0`, `pytest==8.2.0`, `pytest-asyncio==0.23.6`. Do not "helpfully" bump anything while pinning reporting-service — the point is to match the siblings exactly, not to modernize.
- **No business logic changes.** Every edit here is a default value, a declaration deletion, a version pin, or an env wire. `summarizer.py`, `reader.py`, and both `main.py` files are untouched, which is why Verification step 5 can demand a byte-equivalent `summary.json`.
- **`.env` must not be committed.** It is in `.gitignore`, so `git add .` is safe, but stage explicitly anyway and mention in the commit body that the matching `.env` edit is local-only.
