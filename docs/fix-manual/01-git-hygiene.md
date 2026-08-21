# 01 — Untrack the committed venv and Python bytecode

**Pain rank:** 1 of 7 · **Effort:** ~15 minutes (one commit, no code changes) · **Risk:** low (index-only; no history rewrite, no file deleted from disk) · **Touches:** `.gitignore` (modified); `dedup-service/venv/**` and every `**/__pycache__/**` path (untracked from the index, content untouched)

## The Issue

This repo tracks a complete Python virtual environment and a pile of compiled bytecode.

Measured on `develop` (and on any branch cut from it):

| What | Tracked files |
|---|---|
| Total tracked files | **4235** |
| `dedup-service/venv/**` | **3945** |
| `**/__pycache__/**` | **1845** (1773 of them *inside* that venv, 72 outside it) |
| `**/.pytest_cache/**` | 0 (nothing tracked, nothing on disk) |
| Everything that actually belongs in the repo | **218** |

So 4017 of 4235 tracked files — 95% of the repo — are build artifacts. The 72 `__pycache__` files outside the venv are spread across `config-service/`, `dedup-service/`, `reporting-service/`, `storage-service/tests/` and the root `tests/` directory, and 67 of them are `cpython-314` bytecode (compiled by a local Python 3.14 venv) while the containers and the venv on disk are Python 3.12 — they are stale as well as unwanted.

And `.gitignore` does nothing about any of it. The whole file today is five lines:

```
.worktrees/
.agora-code/
.claude/
.mcp.json
.env
```

No `venv/`, no `__pycache__/`, no `*.pyc`, no run-output rule.

## Why It Hurts

- **Every `git add -A` re-sweeps the junk.** Any later task in the hardening plan that stages broadly picks up freshly-recompiled `.pyc` files, so diffs are unreviewable and commits are noisy.
- **`git status` is useless.** Recompiled bytecode shows as modified files, burying real changes.
- **Clones are heavy and the venv is a lie.** A cloned venv is non-relocatable: its `bin/` shebangs and `pyvenv.cfg` point at the original machine's interpreter path, so it cannot be activated by whoever clones it. It is dead weight that also *looks* usable, which wastes a newcomer's first hour.
- **Merge conflicts in binary garbage.** Two branches that both ran tests conflict on `.pyc` files, and there is no meaningful resolution.
- **Grep and tooling noise.** Code search, linters and IDE indexers walk 4000 irrelevant files unless separately configured to skip them.

## Before You Start

1. **Read the decision, don't relitigate it.** The fix is *untrack-only*: `git rm --cached` plus a `.gitignore`. There is **no history rewrite** — no `git filter-repo`, no `filter-branch`, no force-push. The blobs stay in history; we only stop tracking them going forward. This is a deliberate call by the repo owner (see the "No history rewrite" line under *Global Constraints* in `docs/superpowers/plans/2026-08-20-repo-hardening.md`).
2. **Know what must stay tracked.** `outputs/` holds ten files that are **test fixtures, not run output**, and they must remain tracked:

   ```bash
   git ls-files outputs
   ```

   Expected — exactly these 10 lines:

   ```text
   outputs/dedup_registry.json
   outputs/run_mock_test/contacts.csv
   outputs/run_mock_test/deduped_records.jsonl
   outputs/run_mock_test/dropped_records.jsonl
   outputs/run_mock_test/enriched_records.jsonl
   outputs/run_mock_test/leads.csv
   outputs/run_mock_test/raw_records.jsonl
   outputs/run_mock_test/run_config.json
   outputs/run_mock_test/scored_records.jsonl
   outputs/run_mock_test/summary.json
   ```

   The new `.gitignore` ignores `outputs/*` and then **negates** these two paths back in. If you skip the negation you will silently untrack the fixtures and later test tasks will fail with missing-input errors.
3. **Start from a clean working tree.** `git status --porcelain` should be empty (or contain only changes you deliberately want to carry). Uncommitted work mixed into this commit makes the rollback in the last section imprecise.
4. **Run this in exactly one worktree.** Git worktrees of the same repository share a single index only per-worktree, but they share the object store and the branch namespace; more importantly, staging 4017 deletions in two places at once is a mess. Pick one checkout and stay in it.
5. **Do not delete anything from disk.** `--cached` is mandatory on every `git rm` below. Without it you delete `dedup-service/venv/` from the filesystem, which breaks anyone currently using it.
6. **Tooling:** plain `git` (verified against git 2.55.0), plus `xargs` from GNU coreutils/findutils. No Python, no Docker, no network needed for this issue.

## Steps

### Step 1 — Create the working branch

```bash
git checkout develop
git pull --ff-only
git checkout -b chore/repo-hardening
```

Expected: `Switched to a new branch 'chore/repo-hardening'`. If the branch already exists (a previous task created it), use `git checkout chore/repo-hardening` instead and skip the `pull`.

### Step 2 — Record the baseline

This is the "failing test" for this issue. Capture it before touching anything, so you can prove the fix worked.

```bash
git ls-files | wc -l
git ls-files | grep -c 'venv/'
git ls-files | grep -c '__pycache__'
git ls-files | grep -c '\.pytest_cache' || true
```

Expected, in order:

```text
4235
3945
1845
0
```

Notes on those numbers:
- The `|| true` on the last line is needed because `grep -c` exits 1 when the count is 0, which would abort a `set -e` script.
- `4235` is the count *today*, on a `develop` that contains the hardening plan document. Every documentation commit shifts it by one, so treat the absolute total as informational. The number that actually matters is the invariant checked in **Verification**: zero tracked `venv/` or `__pycache__` paths.

### Step 3 — Write the new `.gitignore`

Replace the file wholesale — the current five lines are all preserved inside the new content.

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

Expected: no output from the command. `git diff --stat -- .gitignore` then shows exactly one file changed. Sanity-check the shape of the file:

```bash
git diff -- .gitignore
```

Expected: the five original lines are regrouped under comment headers (`.serena/` is newly added — that directory is currently untracked cruft), followed by the Python and `outputs/` blocks.

**Why `outputs/*` and not `outputs/`:** git cannot re-include a file whose *parent directory* has been excluded. `outputs/` would exclude the directory itself and the `!` negations below would be dead. `outputs/*` matches only one level down, so `!outputs/run_mock_test/` can put that directory back, and the files inside it are then never matched by anything. Keep the trailing `/*` and keep the negations after the exclusion — order matters, last matching rule wins.

### Step 4 — Untrack the venv

```bash
git rm -r --cached --quiet dedup-service/venv
```

Expected: no output (that is what `--quiet` buys you). Confirm the size of what you just staged:

```bash
git diff --cached --name-only | wc -l
```

Expected: `3945`.

### Step 5 — Untrack the remaining bytecode and test caches

The venv removal took 1773 of the 1845 `__pycache__` files with it. This clears the other 72, plus any `.pytest_cache` (currently none — the command is a safe no-op).

```bash
git ls-files | grep '__pycache__' | xargs -r git rm --cached --quiet
git ls-files | grep '\.pytest_cache' | xargs -r git rm --cached --quiet
```

Expected: no output from either line. `xargs -r` is what makes the second line a no-op instead of an error when the pipe is empty. No tracked path in this repo contains a space, so plain `xargs` is safe here; if that ever changes, switch to `git ls-files -z ... | xargs -0 -r`.

Confirm the total staged now:

```bash
git diff --cached --name-only | wc -l
```

Expected: `4018` — the 4017 removals plus the modified `.gitignore`.

### Step 6 — Confirm nothing real was untracked

The failure mode of this whole issue is over-deletion. Check it explicitly before committing.

```bash
git status --porcelain | grep '^D ' | grep -v 'venv/\|__pycache__\|pytest_cache' | wc -l
git ls-files outputs | wc -l
ls -l dedup-service/venv/bin/python
```

Expected:

```text
0
10
```

followed by a normal `ls` line for `dedup-service/venv/bin/python` (a symlink or executable — the point is that it still exists on disk). If the first number is anything but `0`, a real source file got caught; inspect it with `git status --porcelain | grep '^D '` and restore it with `git restore --staged <path>`. If the second number is not `10`, the `outputs/` negations in Step 3 are wrong — fix `.gitignore` and re-run `git restore --staged outputs` before continuing.

### Step 7 — Confirm the ignore rules actually bite

```bash
for p in dedup-service/venv/bin/python \
         config-service/__pycache__/config.cpython-314.pyc \
         outputs/run_001/leads.csv \
         outputs/run_mock_test/leads.csv \
         outputs/dedup_registry.json; do
  if git check-ignore -q "$p"; then echo "IGNORED     $p"; else echo "NOT IGNORED $p"; fi
done
```

Expected, exactly:

```text
IGNORED     dedup-service/venv/bin/python
IGNORED     config-service/__pycache__/config.cpython-314.pyc
IGNORED     outputs/run_001/leads.csv
NOT IGNORED outputs/run_mock_test/leads.csv
NOT IGNORED outputs/dedup_registry.json
```

Use `-q` and the `if`, not bare `git check-ignore -v`. With `-v`, git prints the matching rule *including negation rules*, so `outputs/dedup_registry.json` produces the line `.gitignore:21:!outputs/dedup_registry.json	outputs/dedup_registry.json` even though the file is **not** ignored. That output is easy to misread as a failure. `-q` gives you a clean exit code: 0 = ignored, 1 = not ignored.

### Step 8 — Commit

```bash
git add .gitignore
git commit -m "chore: untrack venv and bytecode, add proper .gitignore"
```

Expected: a commit summary reporting **4018 files changed** — 1 modification (`.gitignore`) and 4017 deletions. `git show --stat HEAD | tail -1` confirms it.

## Verification

Run all of it after committing. Every line is copy-pasteable as-is.

```bash
# 1. The invariant: zero tracked build artifacts.
git ls-files | grep -c 'venv/\|__pycache__\|\.pytest_cache' || echo 0
# Expected: 0

# 2. Tracked file count.
git ls-files | wc -l
# Expected: 218  (219 once docs/fix-manual/ is on the branch; ±1 per doc commit)

# 3. Test fixtures survived.
git ls-files outputs | wc -l
# Expected: 10

# 4. Working tree is clean — the ignored files are gone from status entirely,
#    not sitting there as untracked noise.
git status --porcelain | wc -l
# Expected: 0

# 5. The venv is still on disk, unharmed.
test -e dedup-service/venv/pyvenv.cfg && echo "venv intact"
# Expected: venv intact

# 6. Nothing real vanished in the commit.
git show --name-only --format= HEAD | grep -v 'venv/\|__pycache__\|pytest_cache' | grep -c .
# Expected: 1   (just .gitignore)

# 7. A rebuilt cache stays invisible.
mkdir -p config-service/__pycache__ && touch config-service/__pycache__/probe.cpython-312.pyc
git status --porcelain | wc -l
# Expected: 0
rm config-service/__pycache__/probe.cpython-312.pyc
```

If check 1 returns anything other than `0`, the untracking is incomplete — re-run Step 5. If check 4 returns non-zero, read the output: leftover `?? ` lines mean a `.gitignore` rule is missing for whatever is listed.

## Rollback

**If the fix is not yet committed** (you are between Step 3 and Step 8) — unstage the 4017 removals and restore the old `.gitignore`:

```bash
git reset
git checkout HEAD -- .gitignore
git ls-files | wc -l
# Expected: 4235
```

`git reset` with no arguments unstages everything without touching the working tree, so nothing on disk is lost. If you had other work staged before starting, use the narrower form instead:

```bash
git restore --staged dedup-service/venv
git ls-files | grep '__pycache__' >/dev/null && echo "already restored" || git checkout HEAD -- .
```

**If the fix is already committed** (Step 8 done, nothing pushed) — drop the commit and keep the index and worktree as they were before it:

```bash
git reset --hard HEAD~1
git ls-files | wc -l
# Expected: 4235
```

`--hard` is safe *here specifically* because the commit contained no content changes other than `.gitignore` — every "deleted" file still exists on disk and is simply re-added to the index by the reset. Do not use `--hard` if you have since made other edits; use `git revert HEAD` instead, which re-tracks everything as a new commit:

```bash
git revert --no-edit HEAD
git ls-files | wc -l
# Expected: 4235
```

**If the fix is already pushed** — use `git revert`, never `git reset` + force-push. This repo's constraints forbid rewriting published history.

## Notes & Gotchas

- **`.gitignore` has zero effect on tracked files.** This is the single most common reason people think this fix "didn't work". Writing the ignore rules in Step 3 without the `git rm --cached` in Steps 4–5 changes nothing at all. Both halves are required.
- **`--cached` is not optional.** `git rm -r dedup-service/venv` (no `--cached`) deletes 3945 real files from your disk. Type it carefully.
- **The plan document's counts are one file behind.** `docs/superpowers/plans/2026-08-20-repo-hardening.md` states a baseline of 4234 and a target of 217. Both are off by one: they were measured before that plan document was itself committed (`a72434d`). The verified numbers today are **4235 → 218**. The per-category counts in the plan (3945 venv, 1845 `__pycache__`, 1773 of them inside the venv) are correct.
- **The plan's `git check-ignore -v` expectation is misleading.** Step 6 of the plan says `git check-ignore -v outputs/run_mock_test/leads.csv` should print no output, which is true — but the companion check on `outputs/dedup_registry.json` *does* print a line, because `-v` echoes matching negation rules too. Step 7 above uses `-q` and exit codes to avoid the trap.
- **`.pytest_cache` and `.ruff_cache` are pre-emptive.** Nothing matching them is tracked or present on disk right now. The rules and the Step 5 command exist so that the next person who runs pytest or ruff locally does not reintroduce the problem.
- **`.env` needs no untracking.** Only `.env.example` is tracked; there is no `.env` in the repo or on disk. The `.env` ignore rule is purely preventative.
- **The history still contains the blobs.** `git clone` will still transfer them, and repo size on disk does not shrink. That is the accepted trade-off of untrack-only. Do not "helpfully" reach for `git filter-repo` or a force-push.
- **The tracked venv was Python 3.12, the stray bytecode mostly 3.14.** `dedup-service/venv/lib/python3.12/` on disk versus 67 `cpython-314` `.pyc` files elsewhere — evidence that local venvs drifted off the container's 3.12. That drift is a separate issue in the hardening plan (Task 6); this fix only stops the artifacts from being versioned.
- **A cloned venv would not have worked anyway.** `pyvenv.cfg` and the `bin/` shebangs hardcode the creating machine's interpreter path, so the committed venv was never usable by anyone else. Deleting `dedup-service/venv/` from your own disk and rebuilding it with `uv venv --python 3.12` is a reasonable follow-up, but it is not part of this step.
- **Run this issue first.** Every later task in the plan stages files. Doing this one last means all of those commits are polluted with bytecode.
