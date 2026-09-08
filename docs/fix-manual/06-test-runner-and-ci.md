# 06 — Test runner, CI, and Python 3.12 local venvs

**Pain rank:** 6 of 7 · **Effort:** 60–90 min (most of it waiting on package downloads) · **Risk:** medium (destroys and recreates all local virtualenvs) · **Touches:** `Makefile` (new), `.github/workflows/ci.yml` (new), `<svc>/.venv/` × 7 (rebuilt), `dedup-service/venv/` (deleted)

---

## The Issue

Three defects, one root cause — nobody ever defined "how you run the tests here".

1. **No test runner.** There is no `Makefile`, no `tox.ini`, no script. The only instruction is a hand-rolled loop in `RUNBOOK.md`:

   ```bash
   for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service; do
     echo "=== $svc ==="
     (cd $svc && pytest tests/ -q)
   done
   cd reporting-service && pytest ../tests/ -q
   ```

   That loop lists **six** services (`reporting-service` is missing from it), special-cases the seventh because its tests live in the repo-root `tests/` directory, and — critically — **exits 0 even when a suite fails**, because a shell `for` loop returns the status of its last iteration only.

2. **No CI.** There is no `.github/` directory at all. Nothing runs the suites on push or on a pull request, so "green" is whatever the last developer remembers seeing on their laptop.

3. **Python version drift.** Every service container is `FROM python:3.12-slim`, but the local virtualenvs were built with the developer's system interpreter, Python **3.14.7**. Tests pass locally on an interpreter that never runs in production.

Verified in this repo:

| Service | Local venv dir | venv Python | Dockerfile base |
|---|---|---|---|
| config-service | `.venv/` | 3.14.7 | `python:3.12-slim` |
| scraping-service | *(none)* | — | `python:3.12-slim` |
| enrichment-service | `.venv/` | 3.14.7 | `python:3.12-slim` |
| filtering-service | `.venv/` | 3.14.7 | `python:3.12-slim` |
| dedup-service | `venv/` | 3.12.13 | `python:3.12-slim` |
| storage-service | *(none)* | — | `python:3.12-slim` |
| reporting-service | *(none)* | — | `python:3.12-slim` |

So the naming really is inconsistent (`dedup-service` is the odd one with `venv/`), but the picture is messier than "all venvs are 3.14": **only three venvs exist on 3.14, three services have no venv at all, and `dedup-service/venv` is already on 3.12.13.** The remaining drift evidence is in the bytecode — `find . -name '*.pyc'` outside the venvs returns 173 `cpython-314` files against 5 `cpython-312`, including `tests/__pycache__/test_main.cpython-314-pytest-9.0.2.pyc`: the reporting suite was last run on Python 3.14 with **pytest 9.0.2**, while the pinned version for this repo is `pytest==8.2.0`.

## Why It Hurts

- **Failures are invisible.** The RUNBOOK loop swallows non-zero exits. If `filtering-service` breaks and `storage-service` passes, the loop prints the failure in the middle of a wall of output and then exits 0. Nobody notices.
- **`reporting-service` is never tested by the documented loop.** It is not in the service list, and its `pytest ../tests/` special case is easy to skip.
- **"Works on my machine" is structural, not anecdotal.** 3.14 vs 3.12 is two minor versions of stdlib behaviour, deprecation removals, and dependency-resolution differences. `pytest 9.0.2` vs the pinned `8.2.0` changes collection and fixture semantics outright. A green local run says nothing about the container.
- **No CI means no gate.** A pull request can merge with three broken suites and there is no artifact of that anywhere.
- **The venv layout blocks automation.** Any runner — Makefile, CI, or a shell one-liner — has to special-case `dedup-service/venv` versus everyone else's `.venv`.

## Before You Start

**Prerequisite — Issue 02 must be done first.** Both `make test` and the CI workflow in this manual invoke `cd reporting-service && pytest -q`. Right now `reporting-service/` has **no `tests/` directory at all** (verified: `ls: cannot access 'reporting-service/tests': No such file or directory`) — its tests are still in the repo-root `tests/`, it has no `pytest.ini`, and no `conftest.py`. If you apply this fix before Issue 02, the `reporting-service` matrix leg and the seventh loop iteration will collect zero tests or error out. **Do Issue 02, then this one.**

**Strongly recommended — do Issue 01 (git hygiene) first too.** `dedup-service/venv/` is **tracked in git**: 3945 of the repo's 4235 tracked files live inside it. Step 3 below deletes that directory. If `.gitignore` has not been fixed and the files have not been `git rm --cached`'d yet, `git status` will immediately show 3945 deletions staged for you to sort out. Order of operations: Issue 01, Issue 02, then this.

**Dependency pins are FROZEN.** `fastapi==0.111.0`, `uvicorn[standard]==0.29.0`, `pydantic==2.7.1`, `pydantic-settings==2.2.1`, `httpx==0.27.0`, `playwright==1.44.0`, `pytest==8.2.0`, `pytest-asyncio==0.23.6`, `respx==0.21.1`. **If a suite fails only on Python 3.12, you report the failure with its full output. You do NOT bump a library to make it green.** Changing a pin to chase a green test is out of scope for this fix and silently changes what runs in production. Capture the traceback, stop, and hand it to whoever owns the plan.

**Note on the unpinned services.** `config-service/requirements.txt`, `filtering-service/requirements.txt`, and `reporting-service/requirements.txt` list bare package names with **no versions**. Rebuilding their venvs (and every CI run) resolves whatever is newest on PyPI that day — that is how `pytest 9.0.2` got into the reporting bytecode. This fix does not pin them; Issue 05 does. Until then, expect those three suites to be the flaky ones, and if one of them fails, check the installed version before you suspect Python 3.12.

**Tooling check** (all read-only, safe to run now):

```bash
cd /path/to/prospectingBot
uv --version                # expect: uv 0.10.8 (or newer)
python3 --version           # expect: Python 3.14.7  ← the system interpreter, not what we want
python3.12 --version        # expect: Python 3.12.13 (a uv-managed build on PATH)
make --version | head -1    # expect: GNU Make 4.4.1
docker compose version      # expect: Docker Compose v2.x
```

`uv` lives at `~/.local/bin/uv` and is on `PATH`. A `python3.12` **is** already available at `~/.local/bin/python3.12` (a symlink into uv's managed-Python store), so `uv venv --python 3.12` will resolve instantly rather than downloading an interpreter.

**What you are about to destroy.** Step 3 runs `rm -rf` on every service venv. Anything you pip-installed into one by hand — `ipython`, `ruff`, a debugger, an editable local package — is gone and is not in any `requirements.txt`. Write down what you need before you start. Expect a few hundred MB up to roughly 1 GB of wheel downloads on a cold `uv` cache (`enrichment-service` and `scraping-service` each pull `playwright==1.44.0`), and comparable disk use across the seven new venvs. On a warm cache the whole rebuild is a couple of minutes.

**Do not run this while the stack is up.** The `up` and `mock` targets you write in Step 6 bind ports 8000–8006. Bring down anything already listening first (`docker compose ps`).

---

## Steps

### Step 1 — Demonstrate the drift

Print each service's venv interpreter next to the base image its Dockerfile declares. Run from the repo root.

```bash
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  v=$(ls -d "$svc/.venv" "$svc/venv" 2>/dev/null | head -1)
  from=$(grep -m1 '^FROM' "$svc/Dockerfile")
  if [ -n "$v" ] && [ -x "$v/bin/python" ]; then
    printf '%-22s %-8s %-14s | %s\n' "$svc" "$(basename "$v")" "$("$v/bin/python" --version 2>&1)" "$from"
  else
    printf '%-22s %-8s %-14s | %s\n' "$svc" "-" "NO VENV" "$from"
  fi
done
```

Expected: exactly this, and it is the bug in one screen — three services on 3.14, three with nothing, one on `venv/` instead of `.venv/`, all seven containers on 3.12.

```
config-service         .venv    Python 3.14.7  | FROM python:3.12-slim
scraping-service       -        NO VENV        | FROM python:3.12-slim
enrichment-service     .venv    Python 3.14.7  | FROM python:3.12-slim
filtering-service      .venv    Python 3.14.7  | FROM python:3.12-slim
dedup-service          venv     Python 3.12.13 | FROM python:3.12-slim
storage-service        -        NO VENV        | FROM python:3.12-slim
reporting-service      -        NO VENV        | FROM python:3.12-slim
```

Confirm all seven images agree, and pick up the bytecode evidence too:

```bash
grep -h '^FROM' */Dockerfile | sort | uniq -c
find . -name '*.pyc' -not -path '*/.venv/*' -not -path '*/venv/*' -not -path './.worktrees/*' \
  | sed 's/.*\.\(cpython-[0-9]*\).*/\1/' | sort | uniq -c
ls tests/__pycache__/
```

Expected: `7 FROM python:3.12-slim` plus `1 FROM debian:bookworm-slim` (that is `obscura/`, not a Python service); then `173 cpython-314` against `5 cpython-312`; and a filename like `test_main.cpython-314-pytest-9.0.2.pyc` — a Python 3.14 / pytest 9.0.2 run against a repo pinned to pytest 8.2.0.

### Step 2 — Record the baseline pass counts

Before you delete anything, note how many tests currently pass, so you can prove Step 4 did not lose any. Only three services have a venv, so this baseline is partial by nature — that is fine, it is the only baseline that exists.

```bash
for svc in config-service enrichment-service filtering-service; do
  printf '=== %s\n' "$svc"
  (cd "$svc" && .venv/bin/pytest -q 2>&1 | tail -2)
done
(cd dedup-service && venv/bin/pytest -q 2>&1 | tail -2)
```

Expected: four summary lines like `23 passed in 1.14s`. Copy them into your notes verbatim. If a suite is already red on 3.14, note that too — it is pre-existing and not something Python 3.12 broke.

### Step 3 — Delete the old venvs, including the odd `venv/`

Destructive. Re-read the warning in **Before You Start**. This removes locally pip-installed extras that are not in any `requirements.txt`.

```bash
cd /path/to/prospectingBot
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  rm -rf "$svc/.venv" "$svc/venv"
done
ls -d */.venv */venv 2>/dev/null || echo "no venv directories remain"
```

Expected: `no venv directories remain`.

If Issue 01 is not done yet, `git status --short | head` now shows thousands of ` D dedup-service/venv/...` lines. Do **not** commit them from here — go do Issue 01, which handles the untracking properly with `git rm --cached`.

### Step 4 — Rebuild all seven venvs on Python 3.12, standardized on `.venv/`

`uv venv` does **not** install `pip` into the new environment unless you pass `--seed`. Without it, `.venv/bin/pip` does not exist and the install step fails with `no such file or directory`. Use `--seed` so ad-hoc `pip` still works, and let `uv pip install` do the actual resolve — it is far faster and shares one wheel cache across all seven.

```bash
cd /path/to/prospectingBot
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  printf '=== %s\n' "$svc"
  ( cd "$svc" \
    && uv venv --seed --python 3.12 .venv \
    && uv pip install --python .venv/bin/python -q -r requirements.txt ) || { echo "FAILED: $svc"; break; }
done
```

Expected: seven `=== <service>` headers, each followed by uv's `Creating virtual environment at: .venv` and a silent install. No `FAILED:` line. `enrichment-service` and `scraping-service` take the longest (`playwright==1.44.0`).

Now confirm the version and the naming are uniform:

```bash
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  printf '%-22s %s  (pytest: %s)\n' "$svc" \
    "$("$svc/.venv/bin/python" --version 2>&1)" \
    "$("$svc/.venv/bin/pytest" --version 2>&1 | head -1)"
done
ls -d */venv 2>/dev/null || echo "no stray venv/ directories"
```

Expected: seven lines all reading `Python 3.12.13`, and `no stray venv/ directories`. The four pinned services report `pytest 8.2.0`; `config-service`, `filtering-service`, and `reporting-service` report whatever is newest, because their requirements are unpinned (see **Before You Start**).

### Step 5 — Run all seven suites on 3.12 and compare to the baseline

```bash
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  printf '=== %s\n' "$svc"
  (cd "$svc" && .venv/bin/pytest -q 2>&1 | tail -3)
done
```

Expected: seven green summaries. The three services that had a 3.14 baseline in Step 2 must report the **same** pass counts.

If a suite fails: capture the full output (`cd <svc> && .venv/bin/pytest -q 2>&1 | tee /tmp/<svc>-312.log`), note the installed version of the library in the traceback (`.venv/bin/pip show <lib>`), and **report it**. Do not edit a pin. A failure here is a real finding about the code running on the version the containers use.

### Step 6 — Write the Makefile

Create `Makefile` in the repo root with exactly this content. **Every recipe line must start with a literal TAB character, not spaces.** See the warning after the block.

```makefile
SERVICES := config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service
PY := 3.12

.PHONY: install test up down mock logs clean

## Rebuild every service venv on Python $(PY) and install its pinned requirements.
install:
	@for s in $(SERVICES); do \
		echo "=== $$s"; \
		( cd $$s \
		  && uv venv --seed --python $(PY) .venv \
		  && uv pip install --python .venv/bin/python -q -r requirements.txt ) || exit 1; \
	done
	@echo "install: all $(words $(SERVICES)) venvs ready on Python $(PY)"

## Run all 7 suites. Aggregates failures; exits non-zero if ANY suite failed.
test:
	@fail=0; failed=""; \
	for s in $(SERVICES); do \
		echo "=== $$s"; \
		if ( cd $$s && .venv/bin/pytest -q ); then :; else fail=1; failed="$$failed $$s"; fi; \
	done; \
	if [ $$fail -ne 0 ]; then echo "FAILED:$$failed"; else echo "all $(words $(SERVICES)) suites passed"; fi; \
	exit $$fail

up:
	docker compose up -d --build

down:
	docker compose down

## Drive the tracked mock fixtures through storage + reporting.
mock:
	curl -fsS -X POST http://localhost:8005/store/run  -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
	@sleep 5
	curl -fsS -X POST http://localhost:8006/report/run -H "Content-Type: application/json" -d '{"run_id":"run_mock_test"}'
	@sleep 5
	@cat outputs/run_mock_test/summary.json

logs:
	docker compose logs -f --tail=100

clean:
	find . -type d -name __pycache__ -not -path "*/.venv/*" -not -path "./.worktrees/*" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -not -path "*/.venv/*" -not -path "./.worktrees/*" -exec rm -rf {} + 2>/dev/null || true
	@echo "clean: bytecode and pytest caches removed"
```

Expected: `Makefile` exists at the repo root and `make -n test` prints the loop without running it.

**TABS, not spaces.** Make requires a hard TAB as the first character of every recipe line, including the continuation lines inside the `for` loops. If you paste spaces instead, GNU Make 4.4.1 fails immediately with a message like:

```
Makefile:8: *** missing separator.  Stop.
```

and when the line is indented with eight spaces, GNU Make is more explicit:

```
Makefile:8: *** missing separator (did you mean TAB instead of 8 spaces?).  Stop.
```

The line number points at the **first** offending recipe line, not the target. Verify with `cat -A Makefile`: real recipe lines begin with `^I`. Anything beginning with spaces is broken.

**Why `test` looks like that.** A recipe line is one shell invocation, so the whole loop is joined with `\` into a single shell command; `$$` escapes `$` so the shell — not make — expands `s`, `fail`, and `failed`. The `if ...; then :; else fail=1; fi` form is deliberate: writing the naive

```bash
for s in $(SERVICES); do (cd $$s && .venv/bin/pytest -q); done
```

makes the recipe exit with the status of the **last** iteration only. `reporting-service` passing would mask `filtering-service` failing, which is exactly the bug in the current RUNBOOK loop. Accumulating into `fail` and ending with `exit $$fail` makes any single red suite fail the whole target, and `FAILED:$$failed` names them so you do not have to scroll.

Two notes on the recipes: `mock` prints `summary.json` because that is what the pipeline writes today — once Issue 07–09 land the `run_state.json` observability file, change that last line to `@cat outputs/run_mock_test/run_state.json`. And `clean` excludes `.venv/` and `.worktrees/` so it never touches installed packages or a sibling worktree.

### Step 7 — Run the Makefile

```bash
cd /path/to/prospectingBot
make test; echo "exit=$?"
```

Expected: seven `=== <service>` headers, seven pytest summaries, then `all 7 suites passed` and `exit=0`.

Prove the aggregation actually works — a runner that cannot fail is not a runner:

```bash
printf '\ndef test_deliberate_failure():\n    assert False\n' >> config-service/tests/test_config.py
make test; echo "exit=$?"
git checkout -- config-service/tests/test_config.py
```

Expected: the `config-service` suite reports `1 failed`, the loop keeps going through the remaining six, and the final lines are `FAILED: config-service`, `make: *** [Makefile:18: test] Error 1`, and `exit=2`. (The recipe exits 1; `make` itself reports 2 when a target fails — either way it is non-zero, which is all a CI runner or a shell `&&` chain cares about.) Then the `git checkout` restores the file — confirm with `git status --short config-service/tests/test_config.py` returning nothing.

Check the other targets resolve without executing them:

```bash
make -n up down logs clean
```

Expected: the underlying `docker compose` and `find` commands printed, nothing run.

### Step 8 — Write the CI workflow

Create `.github/workflows/ci.yml` (the `.github/` and `.github/workflows/` directories do not exist yet — `mkdir -p .github/workflows` first).

```yaml
name: CI

on:
  push:
    branches: [main, develop]
  pull_request:

jobs:
  test:
    name: test (${{ matrix.service }})
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.12"]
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
          python-version: ${{ matrix.python-version }}
          cache: pip
          cache-dependency-path: ${{ matrix.service }}/requirements.txt

      - name: Install dependencies
        working-directory: ${{ matrix.service }}
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt

      - name: Show resolved versions
        working-directory: ${{ matrix.service }}
        run: |
          python --version
          pip list

      - name: Run tests
        working-directory: ${{ matrix.service }}
        run: pytest -q

  compose:
    name: validate docker compose
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Validate compose file
        run: docker compose config >/dev/null
```

Expected: the file parses (Step 9 checks that) and GitHub shows eight checks per push — seven `test (<service>)` legs plus one `validate docker compose`.

Why each piece is there:

- **`fail-fast: false`** — the default cancels every other leg the instant one fails. With seven independent suites you want the full picture from one push, not the first casualty.
- **single-entry `python-version: ["3.12"]`** — deliberately not a matrix over versions. The containers are `python:3.12-slim`; CI's job is to match them, not to explore version support. Keeping it as a matrix key (rather than a hardcoded string) means the version appears in the job name and is one line to change if the base image ever moves.
- **`working-directory`** — each service is its own project with its own `requirements.txt` and its own `pytest.ini`. Running `pytest -q` from inside the service directory is byte-identical to what `make test` does locally, and it makes each service's `pytest.ini` / `conftest.py` the authority. Do not run `pytest` from the repo root.
- **`Show resolved versions`** — three services have unpinned requirements. When one of them goes red on a Tuesday for no apparent reason, `pip list` in the log tells you which library moved.
- **the `compose` job** — `docker compose config` parses and interpolates `docker-compose.yml` and fails on unknown keys, bad YAML, or a broken `depends_on` reference. It is a two-second guard against merging a compose file that will not start, and it needs no Docker daemon work beyond the CLI.

Note on the compose job: with no `.env` present, `docker compose config` prints `warning: The "APOLLO_API_KEY" variable is not set. Defaulting to a blank string.` for each secret **on stderr** and still exits 0. That is expected in CI. Do not add `set -o pipefail` tricks or a fake `.env` to silence it; the job checks structure, not secrets.

### Step 9 — Sanity-check the workflow locally, without pushing

Parse the YAML and assert the matrix shape, then run the exact command the `compose` job runs.

```bash
cd /path/to/prospectingBot
python3 -c "import yaml" 2>/dev/null || python3 -m pip install --quiet --user pyyaml
python3 - <<'PY'
import yaml
d = yaml.safe_load(open('.github/workflows/ci.yml'))
m = d['jobs']['test']['strategy']['matrix']
svcs = m['service']
assert len(svcs) == 7, f"expected 7 services, got {len(svcs)}: {svcs}"
assert m['python-version'] == ["3.12"], m['python-version']
assert d['jobs']['test']['strategy']['fail-fast'] is False, "fail-fast must be false"
assert 'compose' in d['jobs'], "compose job missing"
print(len(svcs), "services:", " ".join(svcs))
print("python-version:", m['python-version'], "| fail-fast:", d['jobs']['test']['strategy']['fail-fast'])
print("jobs:", list(d['jobs']))
PY
```

Expected:

```
7 services: config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service
python-version: ['3.12'] | fail-fast: False
jobs: ['test', 'compose']
```

If `pyyaml` is not importable, install it into a throwaway environment instead of your system Python: `uv run --with pyyaml python - <<'PY' ... PY`.

Cross-check that the matrix list matches the Makefile's `SERVICES` — the two drifting apart is exactly how `reporting-service` fell out of the RUNBOOK loop:

```bash
diff <(python3 -c "import yaml;print('\n'.join(yaml.safe_load(open('.github/workflows/ci.yml'))['jobs']['test']['strategy']['matrix']['service']))") \
     <(sed -n 's/^SERVICES := //p' Makefile | tr ' ' '\n' | sed '/^$/d') \
  && echo "Makefile SERVICES == CI matrix"
```

Expected: `Makefile SERVICES == CI matrix` with no diff output. (This reads the `SERVICES` line out of the file rather than asking `make -p` for its variable database — `make -p` without a target also *runs* the default goal, which here is `install`, and rebuilding seven venvs is not what you want from a lint check.)

Now run the compose job's command yourself:

```bash
docker compose config >/dev/null; echo "exit=$?"
```

Expected: `exit=0`. Warnings about unset `APOLLO_API_KEY`, `HUNTER_API_KEY`, `BUILTWITH_API_KEY`, `LLM_API_KEY`, `LLM_BASE_URL` on stderr are normal and do not affect the exit code.

### Step 10 — Commit

```bash
cd /path/to/prospectingBot
git add Makefile .github/workflows/ci.yml
git status --short
git commit -m "ci: add make targets and GitHub Actions running all 7 suites on py3.12"
```

Expected: `git status --short` lists exactly `A  Makefile` and `A  .github/workflows/ci.yml` — nothing else. If bytecode or venv paths appear, Issue 01 is not finished; stop and finish it rather than committing them.

---

## Verification

Run all of these from the repo root. Every one must pass before you call this done.

```bash
# 1. All seven venvs exist, are named .venv, and are on 3.12.
for s in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
  "$s/.venv/bin/python" --version; done | sort | uniq -c
# Expected: "7 Python 3.12.13"

# 2. No stray venv/ directory survives.
ls -d */venv 2>/dev/null && echo "STILL PRESENT — fix it" || echo "OK: no venv/ dirs"

# 3. Local venv major.minor matches every Dockerfile base.
grep -h '^FROM' */Dockerfile | grep python | sort -u
# Expected: exactly one line, "FROM python:3.12-slim"

# 4. make test is green and exits 0.
make test; echo "exit=$?"
# Expected: 7 suites, "all 7 suites passed", exit=0

# 5. make test genuinely fails when a suite fails (see Step 7 for the temporary-break method).

# 6. Makefile recipes use tabs.
grep -Pc '^\t' Makefile
# Expected: 25. Then confirm nothing is space-indented:
grep -n '^    ' Makefile && echo "SPACE-INDENTED LINES — fix them" || echo "OK: no space indentation"

# 7. Workflow parses, matrix has 7 entries, fail-fast off (full assert script in Step 9).
python3 -c "import yaml;d=yaml.safe_load(open('.github/workflows/ci.yml'));print(len(d['jobs']['test']['strategy']['matrix']['service']),'services')"
# Expected: "7 services"

# 8. The compose job's command passes locally.
docker compose config >/dev/null; echo "exit=$?"
# Expected: exit=0

# 9. Only the two intended files were added.
git show --stat --oneline HEAD | tail -5
# Expected: Makefile and .github/workflows/ci.yml, nothing else
```

## Rollback

Nothing here touches application code, so rollback is cheap — except that the old 3.14 virtualenvs are gone for good.

**Undo the committed files:**

```bash
git revert --no-edit <commit-sha>      # if already merged/pushed
# or, if the commit is still local and is HEAD:
git reset --hard HEAD~1
rm -rf .github Makefile               # only if the reset left them untracked on disk
```

**Restore the previous local environment layout** (only if you really want 3.14 back — you do not; the containers are 3.12):

```bash
for s in config-service enrichment-service filtering-service; do
  rm -rf "$s/.venv"
  ( cd "$s" && python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt )
done
rm -rf dedup-service/.venv
( cd dedup-service && uv venv --seed --python 3.12 venv && uv pip install --python venv/bin/python -q -r requirements.txt )
```

That reproduces the *shape* of the old state — three 3.14 `.venv`s, one 3.12 `venv/`, three services with nothing — but not any hand-installed extras that were in them. Those are unrecoverable; that is why Step 3 warned you.

**Partial rollback (keep 3.12, drop the tooling):** `git rm -r --cached .github Makefile && rm -rf .github Makefile`. The venvs are correct and independent of the Makefile; you just go back to running pytest by hand.

## Notes & Gotchas

- **Do not bump a pin to fix a red suite.** Restated because it is the single rule most likely to be broken under time pressure. If a test only fails on Python 3.12, the finding *is* the deliverable. Report it with the traceback and the `pip show` output for the library involved.
- **`uv venv` has no `pip` without `--seed`.** The obvious command `uv venv --python 3.12 .venv && .venv/bin/pip install -r requirements.txt` fails with `no such file or directory: .venv/bin/pip`. Either pass `--seed`, or install with `uv pip install --python .venv/bin/python`. This manual does both.
- **Three services have unpinned requirements** (`config-service`, `filtering-service`, `reporting-service`). CI is therefore not reproducible for those three: the same commit can go red weeks later because a transitive dependency released. That is Issue 05's job, and it is why the workflow has a `Show resolved versions` step.
- **The RUNBOOK loop stays wrong until Issue 10 rewrites it.** After this fix, `make test` is the correct entry point but `RUNBOOK.md` still documents the six-service loop with the `pytest ../tests/` special case. Do not "fix" RUNBOOK here — that edit belongs to the documentation task, and touching it from two branches guarantees a conflict.
- **`make mock` needs the stack up.** It POSTs to `localhost:8005` and `localhost:8006`. Run `make up` and wait for containers to become healthy first; the `curl -fsS` flags mean a connection refusal fails the target loudly rather than printing an HTML error.
- **`make -n` is your friend.** Every target here is short enough to dry-run. Use `make -n <target>` to see the expanded shell before you let it near Docker or `rm -rf`.
- **Tabs get eaten by editors and by copy-paste through a browser.** If `make` says `missing separator`, do not read the recipe looking for a logic error — run `cat -A Makefile` and look for a line that should start with `^I` and does not. Configure your editor to keep hard tabs in `Makefile` (most support a per-filename rule; `Makefile` is a standard exception to expand-tabs).
- **`.venv` must be in `.gitignore`.** Issue 01 adds it. If you rebuild venvs before that lands, seven fresh `.venv/` trees become untracked noise in every `git status` and are one careless `git add -A` away from being committed — which is how `dedup-service/venv` got in there in the first place.
- **CI runs `pytest` without a venv.** `actions/setup-python` gives the job a clean 3.12 interpreter, so `pip install -r requirements.txt` goes into the runner's Python directly. That is intentional: the venv exists locally to isolate seven projects on one machine, a problem a fresh CI runner does not have.
- **The `compose` job is not a smoke test.** `docker compose config` validates structure only — it never pulls an image or starts a container. A compose file can validate perfectly and still fail to boot. Healthchecks and startup ordering are Issue 04's territory.
