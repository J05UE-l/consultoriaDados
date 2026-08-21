# 02 — Move reporting-service tests into the service

**Pain rank:** 2 of 7 · **Effort:** 30–45 min · **Risk:** low · **Touches:** `tests/` (deleted), `reporting-service/tests/` (created, 11 files), `reporting-service/conftest.py` (new), `reporting-service/pytest.ini` (new), `RUNBOOK.md` (1 line), `inputs/MOCK_DATA_README.md` (1 line)

---

## The Issue

Every service in this repo keeps its own tests next to its own code: `config-service/tests/`, `scraping-service/tests/`, and so on. reporting-service is the exception. Its tests live in a top-level `tests/` directory at the repo root, and `reporting-service/` has no `tests/` directory at all.

Because the tests sit outside the code they test, they cannot import it. Each test file works around that with a hand-written three-line preamble that pushes `reporting-service/` onto `sys.path`:

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))
```

All 10 test modules under `tests/` carry a copy of this (the three top-level files use `.parent.parent`, the seven files under `tests/test_sections/` use `.parent.parent.parent`).

reporting-service is also the only service with tests but no `pytest.ini`, and it has neither a `conftest.py` nor a `tests/__init__.py`.

Current state, verified:

| Service | `tests/` | `tests/__init__.py` | `pytest.ini` | `conftest.py` |
|---|---|---|---|---|
| config-service | yes | yes | yes | no |
| scraping-service | yes | **no** | **no** | **yes** |
| enrichment-service | yes | yes | **no** | no |
| filtering-service | yes | **no** | yes | no |
| dedup-service | yes | yes | yes | no |
| storage-service | yes | yes | **no** | no |
| reporting-service | **no** | **no** | **no** | **no** |

The three existing `pytest.ini` files are not identical:

```
config-service/pytest.ini      [pytest] / testpaths = tests / asyncio_mode = auto
filtering-service/pytest.ini   [pytest] / testpaths = tests / asyncio_mode = auto
dedup-service/pytest.ini       [pytest] / testpaths = tests          (no asyncio_mode)
```

dedup-service omits `asyncio_mode`; config-service and filtering-service include it. reporting-service has async tests (`reporting-service/main.py` is a FastAPI app, and `tests/test_main.py` uses `httpx.AsyncClient` plus `pytest_asyncio`), so it follows the config/filtering shape: `asyncio_mode = auto`.

The shim to copy is `scraping-service/conftest.py`, four lines, verbatim:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
```

---

## Why It Hurts

1. **`cd reporting-service && pytest` collects nothing.** The only way to run these tests today is `cd reporting-service && pytest ../tests/ -q`, a one-off invocation that no other service needs. Any script, Makefile, or CI job that loops over services with a uniform `cd $svc && pytest tests/ -q` silently skips reporting-service — it reports success while testing nothing.
2. **The path hack is fragile and duplicated 10 times.** It hard-codes the literal directory name `"reporting-service"` and a fixed number of `.parent` hops. Rename the service, or move a test one directory deeper, and every copy breaks with an unhelpful `ModuleNotFoundError`.
3. **The root `tests/` name is a lie.** A newcomer reads `tests/` at the repo root as "the repo's test suite". It is one service's tests out of seven.
4. **Bytecode is tracked.** 18 `.pyc` files under `tests/__pycache__/` and `tests/test_sections/__pycache__/` are committed to git. Moving the directory is the natural moment to stop tracking them.
5. **Two docs already document the wrong command.** `RUNBOOK.md` and `inputs/MOCK_DATA_README.md` both instruct readers to run `pytest ../tests/` from inside reporting-service, cementing the oddity.

Target end state: `cd reporting-service && pytest -q` passes with zero `sys.path` manipulation inside any test file, and the root `tests/` directory no longer exists.

---

## Before You Start

Everything below runs from the repo root. Set it once:

```bash
cd /path/to/prospectingBot
git rev-parse --show-toplevel   # confirm this is the repo you mean
```

Work on a branch, not on `develop`:

```bash
git status --short          # must be empty; commit or stash anything first
git checkout -b chore/repo-hardening develop
```

You need a Python with `pytest`, `pytest-asyncio`, `httpx`, `fastapi`, `pydantic`, and `pydantic-settings` importable. reporting-service has **no** virtualenv of its own (only `config-service`, `enrichment-service`, and `filtering-service` have `.venv/`, and `dedup-service` has a `venv/`). Check whether your system interpreter already satisfies it:

```bash
python3 -c "import pytest, pytest_asyncio, httpx, fastapi, pydantic, pydantic_settings; print('deps ok')"
```

Expected: `deps ok`. If instead you get a `ModuleNotFoundError`, build a venv for the service first and prefix every `pytest` command below with `.venv/bin/`:

```bash
cd reporting-service
uv venv --python 3.12 .venv && .venv/bin/pip install -r requirements.txt
cd ..
```

Note the interpreter you settle on — you must use the **same** one for the baseline count and the final count, or the comparison is meaningless.

This fix changes no application code. Nothing in `reporting-service/*.py` or `reporting-service/sections/*.py` is touched.

---

## Steps

### Step 1 — Record the baseline pass count

This number is the contract for the whole fix. Write it down; you will compare against it in Step 9.

```bash
cd /path/to/prospectingBot
pytest tests -q -p no:cacheprovider 2>&1 | tail -3
```

Expected (exact, on a clean checkout of `develop`):

```
........................                                                 [100%]
24 passed in 0.24s
```

**Expected:** `24 passed`, 0 failed, 0 errors. Record the number. If you see fewer than 24, or any failure, stop — you have a pre-existing problem that this move would hide. Also capture the per-test list so you can diff it later:

```bash
pytest tests -q -p no:cacheprovider --collect-only 2>&1 | grep '::' | sed 's|^tests/||' | sort > /tmp/reporting-tests-before.txt
wc -l /tmp/reporting-tests-before.txt
```

**Expected:** `24 /tmp/reporting-tests-before.txt`.

### Step 2 — Create the destination directory

`reporting-service/tests/` does not exist. `git mv` with multiple sources requires an existing target directory, so create it before moving anything. Also create the package marker — 4 of the 6 other services have one (`config-service`, `dedup-service`, `enrichment-service`, `storage-service`), so this matches the majority idiom.

```bash
mkdir -p reporting-service/tests
touch reporting-service/tests/__init__.py
git add reporting-service/tests/__init__.py
git status --short reporting-service/tests
```

**Expected:** `A  reporting-service/tests/__init__.py` and nothing else.

### Step 3 — Move the test files with `git mv`

Use `git mv` per file, not `git mv tests reporting-service/tests`. Moving the directory wholesale would drag the 18 tracked `__pycache__/*.pyc` files along with it; moving the `.py` files individually leaves the bytecode behind to be deleted in Step 4.

```bash
git mv tests/test_config.py   reporting-service/tests/test_config.py
git mv tests/test_main.py     reporting-service/tests/test_main.py
git mv tests/test_reader.py   reporting-service/tests/test_reader.py

mkdir -p reporting-service/tests/test_sections
git mv tests/test_sections/__init__.py        reporting-service/tests/test_sections/__init__.py
git mv tests/test_sections/test_breakdowns.py reporting-service/tests/test_sections/test_breakdowns.py
git mv tests/test_sections/test_funnel.py     reporting-service/tests/test_sections/test_funnel.py
git mv tests/test_sections/test_header.py     reporting-service/tests/test_sections/test_header.py
git mv tests/test_sections/test_improved.py   reporting-service/tests/test_sections/test_improved.py
git mv tests/test_sections/test_quality.py    reporting-service/tests/test_sections/test_quality.py
git mv tests/test_sections/test_tiers.py      reporting-service/tests/test_sections/test_tiers.py
git mv tests/test_sections/test_top_leads.py  reporting-service/tests/test_sections/test_top_leads.py
```

Verify:

```bash
ls reporting-service/tests reporting-service/tests/test_sections
git ls-files reporting-service/tests | wc -l
```

**Expected:** 11 tracked files under `reporting-service/tests` (`__init__.py`, `test_config.py`, `test_main.py`, `test_reader.py`, and `test_sections/` with `__init__.py` + 7 test modules). No `.pyc` among them.

### Step 4 — Delete the root `tests/` directory, bytecode included

```bash
git rm -r --cached --quiet tests
rm -rf tests
git status --short | grep -c '^D  tests/'
ls tests 2>&1
```

**Expected:** the `grep -c` prints `18` (the tracked `.pyc` files that are now deleted from the index), and `ls tests` prints `ls: cannot access 'tests': No such file or directory`.

### Step 5 — Add the conftest shim

Byte-for-byte the same as `scraping-service/conftest.py`. It puts the service directory itself on `sys.path` so `from config import Settings`, `from main import app`, `from reader import ...`, and `from sections.header import ...` all resolve.

```bash
cat > reporting-service/conftest.py <<'EOF'
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
EOF
diff reporting-service/conftest.py scraping-service/conftest.py && echo "identical to scraping-service"
```

**Expected:** `identical to scraping-service` (no diff output).

### Step 6 — Add `pytest.ini`

```bash
cat > reporting-service/pytest.ini <<'EOF'
[pytest]
testpaths = tests
asyncio_mode = auto
EOF
diff reporting-service/pytest.ini filtering-service/pytest.ini
```

**Expected:** no output from `diff` beyond, at most, a trailing-blank-line difference — `filtering-service/pytest.ini` ends with an extra empty line. The three directives must match. `testpaths = tests` is what makes bare `pytest` (no arguments) collect the suite; `asyncio_mode = auto` matches `config-service` and `filtering-service` and covers the async tests in `test_main.py`.

### Step 7 — Strip the `sys.path` preamble from the 10 moved test files

This is the only step that edits file content, and the only one with a per-file decision. Every one of the 10 modules opens with the same three physical lines 1–3. Line 4 is blank in all 10 and stays.

**Group A — delete lines 1, 2, and 3 (all three).** In these nine files `Path` appears *only* on line 3, so once line 3 goes the `from pathlib import Path` import is dead and must go too.

| File | Line 1 | Line 2 | Line 3 | `Path` used elsewhere? |
|---|---|---|---|---|
| `tests/test_config.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))` | no |
| `tests/test_reader.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent / "reporting-service"))` | no |
| `tests/test_sections/test_breakdowns.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))` | no |
| `tests/test_sections/test_funnel.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))` | no |
| `tests/test_sections/test_header.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))` | no |
| `tests/test_sections/test_improved.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))` | no |
| `tests/test_sections/test_quality.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))` | no |
| `tests/test_sections/test_tiers.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))` | no |
| `tests/test_sections/test_top_leads.py` | `import sys` | `from pathlib import Path` | `sys.path.insert(0, str(Path(__file__).parent.parent.parent / "reporting-service"))` | no |

```bash
cd reporting-service
sed -i '1,3d' \
  tests/test_config.py \
  tests/test_reader.py \
  tests/test_sections/test_breakdowns.py \
  tests/test_sections/test_funnel.py \
  tests/test_sections/test_header.py \
  tests/test_sections/test_improved.py \
  tests/test_sections/test_quality.py \
  tests/test_sections/test_tiers.py \
  tests/test_sections/test_top_leads.py
cd ..
head -3 reporting-service/tests/test_config.py
```

**Expected:** the file now starts with a blank line then `from config import Settings` — no `import sys`, no `from pathlib import Path`.

**Group B — `tests/test_main.py`: delete lines 1 and 3 only. KEEP line 2.** Its body still uses `Path`, at line 20:

```python
def _make_run_dir(tmp_path: Path) -> Path:
```

Delete line 2 and collection fails with `NameError: name 'Path' is not defined`.

```bash
sed -i '1d;3d' reporting-service/tests/test_main.py
head -4 reporting-service/tests/test_main.py
```

(`sed` addresses refer to the original input line numbers, so `1d;3d` deletes exactly old lines 1 and 3 and leaves old line 2 untouched. There is no renumbering to worry about.)

**Expected:**

```
from pathlib import Path

import json
import csv
```

Now confirm no path hacks survive anywhere and that `Path` is still imported exactly where it is used:

```bash
grep -rn "sys.path" reporting-service/tests/ ; echo "exit=$?"
grep -rln "^import sys" reporting-service/tests/ ; echo "exit=$?"
grep -rn "Path" reporting-service/tests/
```

**Expected:** the first two greps print nothing and `exit=1` (no matches, which is the goal). The third prints exactly two lines, both from `test_main.py`: `from pathlib import Path` and `def _make_run_dir(tmp_path: Path) -> Path:`.

### Step 8 — Fix the two docs that still say `../tests/`

`RUNBOOK.md` line 194 and `inputs/MOCK_DATA_README.md` line 145 both document the old invocation, and both loops on the preceding lines omit reporting-service. Fold reporting-service into the loop and drop the special-case line.

```diff
--- a/RUNBOOK.md
+++ b/RUNBOOK.md
@@ -188,10 +188,9 @@
 ```bash
-for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service; do
+for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
   echo "=== $svc ==="
   (cd $svc && pytest tests/ -q)
 done
-cd reporting-service && pytest ../tests/ -q
 ```
```

```diff
--- a/inputs/MOCK_DATA_README.md
+++ b/inputs/MOCK_DATA_README.md
@@ -139,7 +139,6 @@
 # Run all tests
-for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service; do
+for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service reporting-service; do
   echo "=== $svc ==="
   (cd $svc && python -m pytest tests/ -q)
 done
-cd reporting-service && python -m pytest ../tests/ -q
 ```
```

Verify nothing anywhere still points at the old location:

```bash
grep -rn "\.\./tests" --include="*.md" --include="*.yml" --include="*.ini" --include="*.py" . | grep -v docs/superpowers
echo "exit=$?"
```

**Expected:** no output, `exit=1`. (Hits under `docs/superpowers/plans/` are the historical planning document and are left alone on purpose.)

### Step 9 — Run the suite from inside the service and compare to baseline

```bash
cd reporting-service
pytest -q -p no:cacheprovider 2>&1 | tail -3
```

Note: bare `pytest`, no path argument. That is the whole point of the fix.

**Expected:** byte-identical tail to Step 1 —

```
........................                                                 [100%]
24 passed in 0.25s
```

Same 24 passing, 0 failed, 0 errors (the timing figure will vary). Then diff the test list against the baseline to prove nothing was silently dropped:

```bash
pytest -q -p no:cacheprovider --collect-only 2>&1 | grep '::' | sed 's|^tests/||' | sort > /tmp/reporting-tests-after.txt
diff /tmp/reporting-tests-before.txt /tmp/reporting-tests-after.txt && echo "IDENTICAL"
cd ..
```

**Expected:** `IDENTICAL`. Any line in the diff means a test was lost or renamed — do not commit until it is empty.

### Step 10 — Commit

```bash
git add -A reporting-service RUNBOOK.md inputs/MOCK_DATA_README.md
git add -A tests
git status --short
git commit -m "test: move reporting-service tests into the service, drop path hacks"
```

**Expected:** `git status --short` shows renames for the 10 test modules (`R  tests/... -> reporting-service/tests/...`), additions for `reporting-service/conftest.py`, `reporting-service/pytest.ini`, `reporting-service/tests/__init__.py`, deletions for the 19 `tests/**/__pycache__/*.pyc` entries, and modifications to the two docs. Nothing else. The commit succeeds and `git status --short` afterwards is clean apart from untracked `__pycache__`/`.pytest_cache` noise.

---

## Verification

Run all of these after Step 10. Each is independent.

```bash
# 1. Bare pytest works from the service, with the baseline count
(cd reporting-service && pytest -q -p no:cacheprovider 2>&1 | tail -1)
# Expected: 24 passed in <time>

# 2. Root tests/ is gone from disk and from git
ls tests 2>&1                       # Expected: No such file or directory
git ls-files tests | wc -l          # Expected: 0

# 3. No path hacks anywhere in the moved suite
grep -rn "sys.path" reporting-service/tests/   # Expected: no output

# 4. Path import survives only where it is used
grep -rn "from pathlib import Path" reporting-service/tests/
# Expected: exactly one hit, reporting-service/tests/test_main.py:1

# 5. reporting-service now matches its siblings
for s in config-service dedup-service filtering-service reporting-service; do
  printf "%-20s pytest.ini:%s tests/:%s\n" "$s" \
    "$([ -f $s/pytest.ini ] && echo yes || echo no)" \
    "$([ -d $s/tests ] && echo yes || echo no)"
done
# Expected: all four report yes/yes

# 6. The uniform loop that CI will use covers reporting-service
grep -n "reporting-service" RUNBOOK.md | head -5
# Expected: reporting-service appears inside the for-loop, and no
#           "pytest ../tests/" line remains

# 7. No stray bytecode tracked
git ls-files | grep -c "reporting-service/tests.*\.pyc"   # Expected: 0
```

Optional cross-check that the shim is not the only thing holding it up: temporarily rename `reporting-service/conftest.py` and rerun. With `tests/__init__.py` present, pytest's `prepend` import mode already puts the service directory on `sys.path`, so the suite still passes. Rename it back — the conftest is deliberate redundancy that matches `scraping-service` and keeps the suite working even if `tests/__init__.py` is ever removed.

---

## Rollback

Nothing here is destructive to history. Pick the level you need.

Before the Step 10 commit — throw away everything, including the `git mv`s and the deleted directory:

```bash
git reset --hard HEAD
git clean -fd reporting-service/tests reporting-service/conftest.py reporting-service/pytest.ini
git status --short   # Expected: clean; root tests/ restored by the reset
```

After the Step 10 commit — revert it as a new commit (safe on a shared branch):

```bash
git revert --no-edit HEAD
(cd reporting-service && pytest ../tests -q -p no:cacheprovider 2>&1 | tail -1)
# Expected: 24 passed — the old invocation works again
```

Or drop the commit entirely if the branch has not been pushed:

```bash
git reset --hard HEAD~1
```

Partial rollback of just one bad `sed`: recover the pre-edit file from the commit that still had it.

```bash
git show develop:tests/test_main.py > reporting-service/tests/test_main.py
```

Then redo Step 7 Group B on it.

---

## Notes & Gotchas

- **The single most likely mistake is deleting `from pathlib import Path` from `test_main.py`.** It is the one file of the 10 whose body still needs `Path` (line 20, `def _make_run_dir(tmp_path: Path) -> Path:`). Use `sed -i '1d;3d'` there, and plain `sed -i '1,3d'` for the other nine. Never run a blanket `sed -i '1,3d' tests/*.py tests/test_sections/*.py` over all of them.
- **Do not hand-translate the sed command into a sequential editor script.** `sed` evaluates addresses against the original input numbering, so `1d;3d` deletes exactly old lines 1 and 3. An editor macro or Python script that deletes line 1 and *then* line 3 of the already-shortened file would eat old line 4 (the blank separator) instead. If that happens, restore with `git show develop:tests/test_main.py > reporting-service/tests/test_main.py` and redo the step.
- **`tests/test_sections/__init__.py` already exists and is empty (0 bytes).** Move it, do not recreate it. `reporting-service/tests/__init__.py` is the one you must create.
- **`git mv` needs the destination directory to exist** when you pass multiple sources or a directory target. Step 2's `mkdir -p` is not optional.
- **Move `.py` files individually, never the whole directory.** 19 `.pyc` files are tracked under `tests/__pycache__/` and `tests/test_sections/__pycache__/` (some are duplicates from pytest 9.0.2 and 9.0.3 runs). `git mv tests reporting-service/tests` would relocate that garbage into the service. Step 4's `git rm -r --cached tests` is what actually untracks it.
- **The plan document is wrong on two points.** `docs/superpowers/plans/2026-08-20-repo-hardening.md` says `reporting-service/tests/` exists but is empty — it does not exist at all, hence Step 2. And its Task 2 Step 1 baseline command is `cd reporting-service && .venv/bin/pytest ../tests -q`, but reporting-service has no `.venv/`; use a system interpreter that satisfies the imports, or create the venv first as described in Before You Start.
- **The plan also misses Step 8.** Task 2 does not mention `RUNBOOK.md:194` or `inputs/MOCK_DATA_README.md:145`. Skip Step 8 and both files keep documenting a command that no longer works.
- **Version skew is real.** The local interpreter used to verify this fix is Python 3.14.7 with pytest 9.0.2, while the plan's Global Constraints mandate Python 3.12 with `pytest==8.2.0` in containers and CI. The suite passes on both, but do the baseline and the final count on the *same* interpreter — a different one can change the collected count for unrelated reasons and destroy your evidence.
- **`asyncio_mode = auto` is belt-and-braces here.** `tests/test_main.py` already carries explicit `@pytest.mark.asyncio` and `@pytest_asyncio.fixture` decorators, so the suite also passes with a `pytest.ini` that omits the line (dedup-service's shape). Include it anyway: it matches `config-service` and `filtering-service`, which are the other services with async code, and it stops the next async test from needing a decorator to be collected.
- **No application code changes.** If `git diff` after Step 10 shows any hunk in `reporting-service/config.py`, `main.py`, `reader.py`, or `reporting-service/sections/`, you have gone out of scope. Business logic is off limits in this fix.
- **`-p no:cacheprovider`** in the commands above just stops pytest writing a `.pytest_cache/` directory. It is optional and does not affect results; drop it if you prefer.
