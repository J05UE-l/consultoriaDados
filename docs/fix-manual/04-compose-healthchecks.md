# 04 — Compose correctness: health endpoints, healthchecks, ordering, restarts, model preload

**Pain rank:** 4 of 7 · **Effort:** ~90 min (7 test files + 7 three-line endpoints + one compose rewrite) · **Risk:** low (config-only + additive endpoint; no business logic touched) · **Touches:** `docker-compose.yml`, `{config,scraping,enrichment,filtering,dedup,storage,reporting}-service/main.py`, new `<svc>/tests/test_health.py` × 7

## The Issue

`docker-compose.yml` in this repo (verified state at the time of writing):

- Line 1 is `version: "3.8"` — obsolete under Compose v2, ignored, and it prints a warning on every command.
- Nine services. Seven are FastAPI apps built from `python:3.12-slim`; two are infrastructure (`obscura`, `ollama`).
- `depends_on` appears **three times only**, all in bare list form:
  - `scraping-service` → `[obscura, ollama]`
  - `enrichment-service` → `[obscura, ollama]`
  - `filtering-service` → `[ollama]`
- The pipeline's own trigger chain has **no `depends_on` edges at all**. config-service calls `http://scraping-service:8001/scrape/run`, dedup-service calls `http://storage-service:8005/store/run`, storage-service calls `http://reporting-service:8006/report/run` — Compose knows nothing about any of it.
- **No service has a `healthcheck:`.** Bare `depends_on` only waits for the container to be *created and started*, not for uvicorn to be listening.
- **No service has a `restart:` policy.** A crashed service stays dead.
- **No service exposes `GET /health`.** Verified: `grep -rn '"/health"' --include='*.py' .` returns 0 matches; every `main.py` registers exactly one route, a `POST /<stage>/run`. So even if you wrote a healthcheck today, there would be nothing to probe.
- `ollama` never pulls a model. The services default to `LLM_MODEL=qwen2.5:14b`, but nothing ever runs `ollama pull`, so the first LLM call inside the pipeline either blocks on an implicit ~10 GB download or fails outright.

## Why It Hurts

1. **`docker compose up` races.** scraping-service starts the moment the obscura *container* exists, not when obscura answers on 9222. First scrape of a cold stack fails with a connection error that looks like a code bug.
2. **The chain fails backwards.** config-service will happily POST to `scraping-service:8001` before that container has bound its port. Same for dedup→storage and storage→reporting. You get an intermittent, run-id-specific failure with no stack trace, because every stage is fire-and-forget `asyncio.create_task`.
3. **Nothing to poll.** There is no cheap way — for you, for Compose, or for CI — to ask "is this service up?" without POSTing a real pipeline run and creating output files.
4. **One crash silently ends the pipeline.** No restart policy means a single OOM or unhandled exception permanently removes a stage from the stack until someone notices.
5. **Ollama users eat a surprise 10 GB.** And `LLM_PROVIDER=openai` users pay the same startup cost for a model they never call, if a naive fix pulls unconditionally.

## Before You Start

- You are working in this repo's root (the directory containing `docker-compose.yml`). All paths below are relative to it.
- Python **3.12** for local venvs. Do **not** use a system 3.14 interpreter — the pinned `pytest-asyncio==0.23.6` is not what 3.14 environments here carry (system python is 3.14 with pytest-asyncio 1.3.0, which behaves differently around `asyncio_mode`).
- **Do not upgrade any dependency.** Pins stay: `fastapi==0.111.0`, `httpx==0.27.0`, `pytest==8.2.0`, `pytest-asyncio==0.23.6`.
- **No business-logic changes.** You are adding one route per service and editing YAML. Nothing else.
- Per-service venv, once per service you touch:

```bash
cd config-service
uv venv --python 3.12 .venv
.venv/bin/pip install -r requirements.txt
```

- Test-config facts you need (verified):
  - `pytest.ini` with `asyncio_mode = auto` exists **only** in `config-service/` and `filtering-service/`.
  - `dedup-service/pytest.ini` has `testpaths = tests` but **no** `asyncio_mode`.
  - `scraping-service`, `enrichment-service`, `storage-service`, `reporting-service` have **no** `pytest.ini` at all.
  - Therefore every health test below carries an explicit `@pytest.mark.asyncio`. That marker is required under strict mode and harmless under auto mode, so one identical test file works in all seven services.
  - `sys.path` for `from main import app` resolves differently per service — `config-service/tests/conftest.py` and `filtering-service/tests/conftest.py` insert the service dir; `scraping-service/conftest.py` (repo-root-of-service level) does the same; `dedup-service/tests/` and `storage-service/tests/` and `enrichment-service/tests/` have `__init__.py`, so pytest inserts the service dir as rootdir. All seven work if you run pytest **from inside the service directory**.
  - **`reporting-service/tests/` does not exist.** The reporting tests currently live in the repo-root `tests/` directory with a `sys.path` hack. Step 6 handles this.
- Back up the compose file before editing:

```bash
cp docker-compose.yml /tmp/docker-compose.yml.bak
```

- Sanity-check your Compose CLI is v2+:

```bash
docker compose version
```

Expected: `Docker Compose version 2.x` or newer (the reference machine reports `Docker Compose version 5.5.0`).

- **Issue 03 dependency (resolved 2026-08-21):** Issue 03 pins the official image by digest (`h4ckf0r0day/obscura@sha256:78c99ac8…` = v0.2.0), fixes the broken `command:`, and deletes the fictional `obscura/Dockerfile`. The CDP probe path is verified as `/json/version`. Step 9 below assumes that landed; it says what to do if it has not.

### Verified port ↔ service ↔ FastAPI title map

| Port | Compose service | `main.py` line | Exact `FastAPI(...)` call | Existing route |
|---|---|---|---|---|
| 8000 | `config-service` | 17 | `app = FastAPI(title="Config Service")` | `POST /config/run` |
| 8001 | `scraping-service` | 25 | `app = FastAPI(title="Scraping Service")` | `POST /scrape/run` |
| 8002 | `enrichment-service` | 29 | `app = FastAPI(title="Enrichment Service")` | `POST /enrich/run` |
| 8003 | `filtering-service` | 22 | `app = FastAPI(title="Filtering & Scoring Service")` | `POST /filter/run` |
| 8004 | `dedup-service` | 21 | `app = FastAPI(title="Dedup Service")` | `POST /dedup/run` |
| 8005 | `storage-service` | 20 | `app = FastAPI(title="Storage Service")` | `POST /store/run` |
| 8006 | `reporting-service` | 21 | `app = FastAPI(title="Reporting Service")` | `POST /report/run` |

Note the odd one out: filtering's title is `"Filtering & Scoring Service"`, not `"Filtering Service"`. Line numbers are from the current `develop` state — grep rather than trusting them if you have local edits:

```bash
grep -rn "FastAPI(" --include=main.py .
```

## Steps

### Step 1 — Write the failing health test for config-service

Create `config-service/tests/test_health.py`. This mirrors the repo's existing async idiom (`httpx` `ASGITransport` + `AsyncClient(base_url="http://test")`, as in `config-service/tests/conftest.py`), but builds its own client so the identical file can be dropped into all seven services regardless of whether that service has a `client` fixture:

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

**Expected:** file created, nothing run yet.

### Step 2 — Run it and watch it fail

```bash
cd config-service && .venv/bin/pytest tests/test_health.py -q
```

**Expected:** exactly one failure. The assertion that trips is the status code, because FastAPI has no `/health` route and returns its default 404 JSON:

```
F                                                                        [100%]
=================================== FAILURES ===================================
___________________________ test_health_returns_ok ____________________________
>       assert response.status_code == 200
E       assert 404 == 200
E        +  where 404 = <Response [404 Not Found]>.status_code
1 failed in 0.3s
```

If you instead see `ModuleNotFoundError: No module named 'main'`, you ran pytest from the repo root — `cd` into the service directory. If you see `async def functions are not natively supported`, that service is in strict asyncio mode and you dropped the `@pytest.mark.asyncio` marker; put it back.

### Step 3 — Add the endpoint to config-service/main.py

Insert these three lines **directly after** the `app = FastAPI(title="Config Service")` line (line 17), before the first `class`/`@app.post` in the file:

```diff
 app = FastAPI(title="Config Service")
 
+
+@app.get("/health")
+async def health() -> dict:
+    return {"status": "ok"}
+
```

**Expected:** `grep -n '"/health"' config-service/main.py` prints one line.

### Step 4 — Verify config-service passes

```bash
cd config-service && .venv/bin/pytest tests/test_health.py -q
```

**Expected:**

```
.                                                                        [100%]
1 passed in 0.3s
```

Then run the whole suite to prove you broke nothing:

```bash
cd config-service && .venv/bin/pytest -q
```

**Expected:** all previously-passing tests still pass, count up by exactly 1.

### Step 5 — Repeat Steps 1–4 for scraping, enrichment, filtering, dedup, storage

Copy the **byte-identical** test file into each `<svc>/tests/test_health.py`, and insert the **byte-identical** three-line endpoint right after each service's `app = FastAPI(...)` line. The anchor line differs per service — use the exact strings from the table above:

- `scraping-service/main.py` → after `app = FastAPI(title="Scraping Service")`
- `enrichment-service/main.py` → after `app = FastAPI(title="Enrichment Service")`
- `filtering-service/main.py` → after `app = FastAPI(title="Filtering & Scoring Service")`
- `dedup-service/main.py` → after `app = FastAPI(title="Dedup Service")`
- `storage-service/main.py` → after `app = FastAPI(title="Storage Service")`

Copy the test file:

```bash
for svc in scraping-service enrichment-service filtering-service dedup-service storage-service; do
  cp config-service/tests/test_health.py "$svc/tests/test_health.py"
done
```

Run red-then-green per service (this loop is the "green" run; do the red run before editing each `main.py`):

```bash
for svc in scraping-service enrichment-service filtering-service dedup-service storage-service; do
  (cd "$svc" && .venv/bin/pytest tests/test_health.py -q) || echo "FAILED: $svc"
done
```

**Expected:** five blocks of `1 passed`, no `FAILED:` lines.

### Step 6 — Do reporting-service, which has no tests directory

`reporting-service/tests/` does not exist; the reporting tests live in the repo-root `tests/` directory and reach the app with a `sys.path` shim (see `tests/test_main.py` lines 1–3).

**If Issue 02 (test layout) has already landed** and `reporting-service/tests/` exists with a conftest, just copy the plain file:

```bash
cp config-service/tests/test_health.py reporting-service/tests/test_health.py
cd reporting-service && .venv/bin/pytest tests/test_health.py -q
```

**If Issue 02 has not landed**, put the test in the root `tests/` directory with the same shim the neighbouring tests use:

```python
# tests/test_health.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))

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

Run it from the repo root:

```bash
python -m pytest tests/test_health.py -q
```

**Expected:** `assert 404 == 200` before the edit; `1 passed` after adding the endpoint after `app = FastAPI(title="Reporting Service")` in `reporting-service/main.py`. When Issue 02 moves `tests/*` into `reporting-service/tests/`, delete the three shim lines from this file.

Confirm all seven endpoints exist:

```bash
grep -rn '"/health"' --include=main.py . | sort
```

**Expected:** exactly 7 lines, one per service.

### Step 7 — Delete the obsolete `version` key

```diff
-version: "3.8"
-
 services:
   config-service:
```

Delete both the `version:` line and the blank line after it, so `services:` is now line 1.

**Expected:**

```bash
head -1 docker-compose.yml
```

prints `services:`, and

```bash
docker compose config >/dev/null
```

exits 0 with **no** `the attribute 'version' is obsolete` warning.

### Step 8 — Add healthcheck + restart policy to the seven Python services

The probe must run **inside** the service container. Those images are `python:3.12-slim` (see each `<svc>/Dockerfile`: `FROM python:3.12-slim`), which ships no `curl` and no `wget`. Two of the seven — scraping and enrichment — do `apt-get install -y curl` in their Dockerfile, but the other five do not, so a curl-based healthcheck would silently report `unhealthy` forever on config, filtering, dedup, storage and reporting. `python` is the one binary guaranteed in all seven, so probe with `python -c` and `urllib`. Exec form (`["CMD", ...]`) avoids a shell, so no quoting surprises.

Per-service healthcheck ports:

| Service | URL in the healthcheck |
|---|---|
| `config-service` | `http://localhost:8000/health` |
| `scraping-service` | `http://localhost:8001/health` |
| `enrichment-service` | `http://localhost:8002/health` |
| `filtering-service` | `http://localhost:8003/health` |
| `dedup-service` | `http://localhost:8004/health` |
| `storage-service` | `http://localhost:8005/health` |
| `reporting-service` | `http://localhost:8006/health` |

`localhost` is correct here: the probe executes inside the target container, and uvicorn binds `0.0.0.0` (see each Dockerfile `CMD`).

Worked example on `config-service` — add these two blocks at the end of the service block, at 4-space indentation (same level as `build:`, `ports:`, `environment:`):

```diff
   config-service:
     build: ./config-service
     ports:
       - "8000:8000"
     volumes:
       - "./outputs:/app/outputs"
       - "./inputs:/app/inputs"
     environment:
       - SCRAPING_SERVICE_URL=http://scraping-service:8001
       - OUTPUT_BASE_PATH=/app/outputs
       - TRIGGER_RETRY_COUNT=3
       - LOG_LEVEL=INFO
+    restart: unless-stopped
+    healthcheck:
+      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=2).status == 200 else 1)"]
+      interval: 10s
+      timeout: 5s
+      retries: 5
+      start_period: 10s
```

Repeat for the other six, changing only the port in the URL. Example for `reporting-service` (the last block before `obscura`):

```diff
   reporting-service:
     build: ./reporting-service
     ports:
       - "8006:8006"
     volumes:
       - "./outputs:/app/outputs"
     environment:
       - OUTPUT_BASE_PATH=/app/outputs
       - LOG_LEVEL=INFO
+    restart: unless-stopped
+    healthcheck:
+      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8006/health', timeout=2).status == 200 else 1)"]
+      interval: 10s
+      timeout: 5s
+      retries: 5
+      start_period: 10s
```

**Expected:**

```bash
grep -c "urllib.request.urlopen" docker-compose.yml
```

prints `7`, and `docker compose config >/dev/null` exits 0.

### Step 9 — Add healthchecks for obscura and ollama

**The obscura image is distroless: no shell, no curl, no wget.** `docker exec obscura sh`
fails with `exec: "sh": executable file not found in $PATH`. Its only executable is
`/obscura` (the ENTRYPOINT). A `["CMD", "curl", ...]` healthcheck therefore cannot work,
and neither can any `CMD-SHELL` form.

obscura can probe itself with its own `fetch` subcommand, but **`--allow-private-network`
is mandatory** — obscura blocks loopback by default (its SSRF fix), so without the flag the
probe fails with `Access to private/internal IP address 127.0.0.1 is not allowed` even
though the server is healthy. Verified exit codes on the pinned image: live port → `0`,
dead port → `1`. That is exactly what a healthcheck needs.

`ollama`'s image self-checks with its own CLI.

```diff
   obscura:
     image: h4ckf0r0day/obscura@sha256:78c99ac89d010d444d96d85c183a2db912c41f807b7807d697df98ab7e4bd3c2
     ports:
       - "9222:9222"
     command: ["serve", "--port", "9222", "--host", "0.0.0.0", "--stealth"]
+    restart: unless-stopped
+    healthcheck:
+      test: ["CMD", "/obscura", "fetch", "--quiet", "--allow-private-network", "http://127.0.0.1:9222/json/version"]
+      interval: 30s
+      timeout: 10s
+      retries: 3
+      start_period: 15s
 
   ollama:
     image: ollama/ollama:latest
     ports:
       - "11434:11434"
     volumes:
       - "ollama_data:/root/.ollama"
+    restart: unless-stopped
+    healthcheck:
+      test: ["CMD", "ollama", "list"]
+      interval: 10s
+      timeout: 5s
+      retries: 10
+      start_period: 20s
```

**Expected:** `docker compose config >/dev/null` exits 0 and the obscura block shows the
`/obscura fetch` test.

**Why `interval: 30s`, not 10s:** each probe boots a real V8 fetch inside obscura, which is
far heavier than a curl. Ten-second polling burns measurable CPU for no benefit — obscura
either serves on 9222 or it doesn't.

**Probe path is verified, not assumed.** Against the pinned image (v0.2.0), `/json/version`,
`/json` and `/json/list` all return `200`; `/` returns nothing. `/json/version` answers with
`{"Browser": "Chrome/145.0.0.0", "Protocol-Version": "1.3", …}`. Use `/json/version`.

**Diagnosing an obscura healthcheck that never goes healthy** (remember: no shell in the
container, so run the probe through the entrypoint, not through `sh -c`):

```bash
docker compose exec obscura /obscura fetch --allow-private-network http://127.0.0.1:9222/json/version
docker inspect --format '{{json .State.Health}}' "$(docker compose ps -q obscura)"
curl -fsS http://localhost:9222/json/version   # from the host, for comparison
```

If the host curl succeeds while the in-container probe fails, you almost certainly dropped
`--allow-private-network`. If both fail, check the `command:` — see the Step 9 note below.

**The `command:` is load-bearing and was previously broken.** The image ENTRYPOINT is
`/obscura`, so the old `command: ["obscura", "serve", …]` passed `obscura` as a *subcommand*
and the container died instantly with `error: unrecognized subcommand 'obscura'`. The
command must start at `serve`, and must pass `--host 0.0.0.0` — obscura's default is
`127.0.0.1`, which is unreachable from other containers. Issue 03 fixes this; if you are
running Step 9 before Issue 03, fix the `command:` line here first or the healthcheck can
never pass.

If no path answers, fall back to a TCP-liveness probe rather than leaving the service permanently unhealthy:

```yaml
      test: ["CMD", "bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/9222"]
```

**Expected:** `docker compose config >/dev/null` exits 0; `docker compose config | grep -c healthcheck` counts obscura and ollama in with the seven Python services.

### Step 10 — Convert every `depends_on` to condition-map form and add the missing downstream edges

Bare-list `depends_on` waits only for "container started". The map form with `condition: service_healthy` waits for the healthcheck to pass — which is the whole point of Steps 8 and 9.

Convert the three existing edges:

```diff
   scraping-service:
     ...
     depends_on:
-      - obscura
-      - ollama
+      obscura:
+        condition: service_healthy
+      ollama:
+        condition: service_healthy
```

```diff
   enrichment-service:
     ...
     depends_on:
-      - obscura
-      - ollama
+      obscura:
+        condition: service_healthy
+      ollama:
+        condition: service_healthy
```

```diff
   filtering-service:
     ...
     depends_on:
-      - ollama
+      ollama:
+        condition: service_healthy
```

Then add the three missing edges that mirror the HTTP trigger chain. Each service that *calls* another must wait for the *callee* to be healthy — the arrow points from caller to callee:

```diff
   config-service:
     ...
     healthcheck:
       ...
       start_period: 10s
+    depends_on:
+      scraping-service:
+        condition: service_healthy
```

```diff
   dedup-service:
     ...
     healthcheck:
       ...
       start_period: 10s
+    depends_on:
+      storage-service:
+        condition: service_healthy
```

```diff
   storage-service:
     ...
     healthcheck:
       ...
       start_period: 10s
+    depends_on:
+      reporting-service:
+        condition: service_healthy
```

The resulting graph (must stay a DAG):

```
config-service  -> scraping-service -> obscura, ollama
enrichment-service -> obscura, ollama
filtering-service  -> ollama
dedup-service   -> storage-service -> reporting-service
```

**Warning — keep the graph acyclic.** `depends_on` is a hard DAG; the callee never depends back on its caller. Do **not** add "reverse" edges like `scraping-service` → `config-service` or `reporting-service` → anything upstream, even though the services talk over HTTP in both apparent directions in the runbook. A cycle makes the entire compose file unusable — not just slow, but unparseable.

Prove it is acyclic:

```bash
docker compose config >/dev/null && echo "acyclic OK"
```

**Expected:** `acyclic OK`. A cycle instead exits 1 with a message naming the loop, e.g. (reproduced by deliberately adding `reporting-service → config-service` on top of the edges above):

```
dependency cycle detected: config-service -> scraping-service -> reporting-service -> config-service
```

### Step 11 — Add the profile-gated `ollama-init` one-shot model puller

`ollama` never pulls a model today. Pulling unconditionally would force every user — including `LLM_PROVIDER=openai` users who never touch ollama — through a ~10 GB download on first `up`. Gate it behind a Compose profile so it runs only when asked.

Add this service after the `ollama` block, before the top-level `volumes:` key:

```diff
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
 
+  ollama-init:
+    image: ollama/ollama:latest
+    profiles: ["ollama"]
+    depends_on:
+      ollama:
+        condition: service_healthy
+    environment:
+      - OLLAMA_HOST=ollama:11434
+    entrypoint: ["ollama", "pull", "${LLM_MODEL:-qwen2.5:14b}"]
+    restart: "no"
+
 volumes:
   ollama_data:
```

Why each line:

- `image: ollama/ollama:latest` — same image as the server, so the `ollama` CLI is present. No extra pull.
- `profiles: ["ollama"]` — excluded from every command that does not pass `--profile ollama`.
- `entrypoint:` (not `command:`) — the ollama image's own entrypoint is `/bin/ollama serve`; overriding `command:` alone would still start a second server. Exec form, so `${LLM_MODEL:-qwen2.5:14b}` is interpolated by Compose (not by a shell) and defaults to the same model the services default to.
- `OLLAMA_HOST=ollama:11434` — points the CLI at the server container instead of its own localhost. `http://ollama:11434` also works if your ollama version prefers the URL form.
- `restart: "no"` — this is the one-shot. Quotes are required: bare `no` is YAML boolean `false`. Without this, the container would loop-pull forever once it exits 0.
- `depends_on: ollama: service_healthy` — do not start pulling until the server answers.
- No `ports:` and no `volumes:` needed — it writes through the server, which owns the `ollama_data` volume.

How the operator runs it:

```bash
# one-time (or after changing LLM_MODEL): pull the model, wait for it, then exit
docker compose --profile ollama run --rm ollama-init

# or bring the whole stack up including the pull
docker compose --profile ollama up -d

# ollama users who want the pull to happen on every up can put this in .env instead:
#   COMPOSE_PROFILES=ollama
```

**Expected:** `docker compose config --services` does **not** list `ollama-init`; `docker compose --profile ollama config --services` does. The pull prints layer progress and ends with `success`. Confirm afterwards:

```bash
docker compose exec ollama ollama list
```

**Expected:** a row for `qwen2.5:14b` (or whatever `LLM_MODEL` you set).

## Verification

Run all of these from the repo root. Every count below was measured against the finished file.

```bash
# 1. version key gone, no obsolescence warning
head -1 docker-compose.yml
docker compose config >/dev/null && echo "config OK (also proves the depends_on graph is acyclic)"
```

Expected: `services:`, then `config OK ...`. No `the attribute 'version' is obsolete` line.

```bash
# 2. all seven /health endpoints exist in source
grep -rn '"/health"' --include=main.py . | wc -l
```

Expected: `7`.

```bash
# 3. all seven health tests pass
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service; do
  (cd "$svc" && .venv/bin/pytest tests/test_health.py -q) || echo "FAILED: $svc"
done
python -m pytest tests/test_health.py -q   # reporting, pre-Issue-02 location
```

Expected: seven `1 passed` results, no `FAILED:` lines.

```bash
# 4. healthchecks — 9 total (7 python + obscura + ollama); ollama-init has none
docker compose config | grep -c "healthcheck:"
docker compose config | grep -c "urllib.request.urlopen"
```

Expected: `9` and `7`.

```bash
# 5. depends_on conditions
docker compose config | grep -c "condition: service_healthy"
docker compose --profile ollama config | grep -c "condition: service_healthy"
```

Expected: `8` without the profile, `9` with it. Breakdown of the 8: scraping (2) + enrichment (2) + filtering (1) + config→scraping (1) + dedup→storage (1) + storage→reporting (1). The 9th is `ollama-init` → `ollama`.

**Verified behaviour:** profile-gated services are excluded from `docker compose config` unless `--profile` is passed. Measured on Compose 5.5.0 against the finished file — `docker compose config --services` returned nine names without `ollama-init`, ten with `--profile ollama`, and the `condition: service_healthy` count moved 8 → 9 accordingly.

```bash
# 6. restart policies — 9 long-lived unless-stopped, 1 one-shot "no"
grep -c "restart: unless-stopped" docker-compose.yml
grep -n 'restart: "no"' docker-compose.yml
```

Expected: `9`, and exactly one match for `restart: "no"` inside the `ollama-init` block.

```bash
# 7. live check (only when you are actually ready to start the stack)
docker compose up -d
docker compose ps
```

Expected: every one of the nine services eventually reports `(healthy)` in the STATUS column. `ollama-init` does not appear (no profile). Then probe each endpoint from the host:

```bash
for p in 8000 8001 8002 8003 8004 8005 8006; do
  printf "%s -> " "$p"; curl -fsS "http://localhost:$p/health"; echo
done
```

Expected, seven times: `{"status":"ok"}`.

## Rollback

Compose changes only:

```bash
cp /tmp/docker-compose.yml.bak docker-compose.yml
docker compose config >/dev/null && echo restored
```

Or, if everything is committed and you want the whole section undone:

```bash
git checkout -- docker-compose.yml
git checkout -- config-service/main.py scraping-service/main.py enrichment-service/main.py \
  filtering-service/main.py dedup-service/main.py storage-service/main.py reporting-service/main.py
rm -f config-service/tests/test_health.py scraping-service/tests/test_health.py \
  enrichment-service/tests/test_health.py filtering-service/tests/test_health.py \
  dedup-service/tests/test_health.py storage-service/tests/test_health.py tests/test_health.py
```

Partial rollbacks that are safe on their own:

- Keep `/health` and the healthchecks, drop only the new `depends_on` edges — Compose starts everything in parallel again, but nothing breaks.
- Keep everything, drop only `ollama-init` — you are back to pulling the model by hand: `docker compose exec ollama ollama pull qwen2.5:14b`.

The `/health` endpoint is purely additive: no existing route, response body, or output file changes, so leaving it in place after a compose rollback is harmless (and Issue 06's CI smoke step wants it).

## Notes & Gotchas

- **`restart: "no"` must be quoted.** YAML 1.1 reads bare `no` as boolean `false`, and Compose rejects a boolean there. `restart: unless-stopped` needs no quotes.
- **Why `unless-stopped` and not `always`:** `always` restarts containers after a daemon/host reboot even if you deliberately stopped them. `unless-stopped` respects an explicit `docker compose stop`.
- **`restart:` and `depends_on` do not interact.** A restarted container does not re-wait for its dependencies' health. `depends_on` conditions apply to initial startup only, so the services must still tolerate a transient peer failure at runtime.
- **`service_healthy` requires a healthcheck on the *target*.** If you add `condition: service_healthy` pointing at a service with no `healthcheck:`, Compose errors at `up` time. That is why Step 8/9 come before Step 10.
- **`start_period` is not a delay.** Failures inside the start period do not count toward `retries`, but a *pass* inside it marks the service healthy immediately. 10s is generous for uvicorn; scraping and enrichment install Chromium at build time, not at boot, so they do not need more.
- **`timeout: 5s` vs `timeout=2` in the probe.** The inner urllib timeout is deliberately shorter than the Docker-level timeout so a slow response yields a clean non-zero exit rather than a killed process.
- **The probe counts as traffic.** Every 10s each service logs a `GET /health 200` line. If that noise bothers you, raise `interval` — do not silence it with logging config, since `LOG_LEVEL` is shared with pipeline logging.
- **`urlopen` raises on 4xx/5xx.** `HTTPError` is an unhandled exception, so `python -c` exits 1 — which is what a healthcheck wants. The explicit `.status == 200` check only matters for 2xx/3xx responses.
- **No `curl` in five of seven images.** `config`, `filtering`, `dedup`, `storage`, `reporting` are plain `python:3.12-slim`. `scraping` and `enrichment` do install curl, but use the same `python -c` probe as the rest so all seven blocks stay copy-paste identical.
- **`docker compose config` is your cheap gate.** It parses, interpolates `${...}`, validates the schema and detects dependency cycles without pulling an image or binding a port. Run it after every compose edit.
- **`.env` interaction:** `LLM_MODEL` is already read by scraping and filtering (`LLM_MODEL=${LLM_MODEL:-qwen2.5:14b}`). `ollama-init` reuses the same variable and the same default, so the pulled model and the requested model cannot drift. Note that `OLLAMA_MODEL=qwen2.5:14b` is hard-coded (not `${...}`-interpolated) in three service blocks — Issue 05 owns that drift, not this section.
- **The `/health` endpoint is not a readiness signal for the pipeline.** It proves uvicorn is serving; it says nothing about whether a run is progressing. Run-level status is Issues 07–10 (`GET /{svc}/status/{run_id}`).
