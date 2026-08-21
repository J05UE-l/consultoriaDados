# Prospecting Bot — Fix Manual

> Seven infrastructure/hygiene defects found in the 2026-08-20 repo audit, each with a
> standalone step-by-step fix guide. No pipeline business logic changes in any of them.

Each section is self-contained: issue, why it hurts, prerequisites, numbered steps with
expected output, verification, rollback, gotchas. Read the section you are executing —
you do not need to read the others, except where a prerequisite is called out below.

| # | Section | Pain | Effort | Risk | Status |
|---|---|---|---|---|---|
| 01 | [Git hygiene](01-git-hygiene.md) — untrack venv + bytecode | 1 | ~15 min | Low | Ready |
| 02 | [Reporting test relocation](02-reporting-tests-relocation.md) | 2 | ~30 min | Low | Ready |
| 03 | [Obscura image pin](03-obscura-build.md) | 3 | ~15 min | Low | **DONE** — applied 2026-08-21 |
| 04 | [Compose healthchecks & ordering](04-compose-healthchecks.md) | 4 | ~1–2 h | Med | Ready (partial dep on 03) |
| 05 | [Config drift](05-config-drift.md) | 5 | ~1 h | Low | Ready |
| 06 | [Test runner & CI](06-test-runner-and-ci.md) | 6 | ~1 h | Low | Needs 02 |
| 07 | [Run-state observability](07-run-state-observability.md) | 7 | ~4–6 h | Med | Needs 02 |

Source plan: [`../superpowers/plans/2026-08-20-repo-hardening.md`](../superpowers/plans/2026-08-20-repo-hardening.md).
Where the plan and these sections disagree, **the sections win** — each was verified against
the working tree, and the corrections are listed in that section's *Notes & Gotchas*.

---

## Section 03 is done — and the original diagnosis was wrong

The audit called `h4ckf0r0day/obscura` a risky third-party image and proposed building from
the repo's own `obscura/Dockerfile` instead. Inverted:

- `github.com/h4ckf0r0day/obscura` **is** upstream (Apache-2.0 Rust headless browser, V8,
  full CDP, `--stealth`). The Docker Hub image is published by that same account — it is the
  official image. Active: 11 tags, v0.1.3 (May) → v0.2.0 (2026-08-08).
- `obscura/Dockerfile` was fiction: wrong org (`tomp2p/obscura`, 404), nonexistent release
  (`v0.3.0`; latest is v0.2.0), wrong asset name (`.zip`; real assets are `.tar.gz`). Never built.
- **Worse: the compose `command:` was broken, so obscura could never start.** ENTRYPOINT is
  `/obscura`, so `command: ["obscura","serve",…]` passed `obscura` as a subcommand and the
  container exited with `error: unrecognized subcommand 'obscura'`. The scraping stage could
  not have worked on a clean stack.

**Applied:** official image pinned by digest (`@sha256:78c99ac8…` = v0.2.0), `command:`
starting at `serve` with `--host 0.0.0.0` (obscura defaults to `127.0.0.1` and would be
unreachable from sibling containers), `obscura/Dockerfile` deleted. Verified by running it:
container stays `Up`, `/json/version` returns `Chrome/145.0.0.0`, and `browser.py`'s existing
`ws://obscura:9222` form matches what upstream documents for Playwright — no code change.

Knock-on for Section 04: **the obscura image is distroless** (no shell, no curl), so the
planned `["CMD","curl",…]` healthcheck cannot work. Section 04 now carries the verified
replacement — `/obscura fetch --quiet --allow-private-network http://127.0.0.1:9222/json/version`,
exit 0 live / 1 dead — with `--allow-private-network` mandatory because obscura blocks
loopback by default.

## Recommended execution order

```
03 ✔ ────────────> 04       (04's obscura healthcheck depends on 03's verified probe path)
01 ──> 02 ──┬──> 06        (make test / CI invoke `cd reporting-service && pytest`)
            └──> 07        (07 needs `import run_state` to resolve in reporting-service)
05 ─────────────> 06        (pin requirements before building venvs, or CI is unreproducible)
```

1. **01 first.** It untracks `dedup-service/venv/` — 3945 of 4235 tracked files. Every later
   `git add` and `git status` is noise until this lands.
2. **02 before 06 and 07.** `reporting-service/` has no `tests/` directory at all, so any
   command of the form `cd reporting-service && pytest` fails until 02 moves the suite in.
3. **05 before 06.** Three `requirements.txt` files are fully unpinned (`config-service`,
   `filtering-service`, `reporting-service`), which is how a repo pinned to pytest 8.2.0
   ended up with pytest 9.0.2 bytecode on disk. Pin first, then build venvs.
4. **03 is already applied**, so 04 can use its verified healthcheck and probe path directly.
5. **07 last.** It is the only section that touches service code paths.

---

## Cross-cutting constraints

Every section inherits these:

- **No business-logic changes.** Scoring, hard filters, dedup thresholds, tier boundaries,
  CSV columns and `summary.json` shape stay byte-identical. Guard:
  `git diff --stat develop -- '*/scoring/*' '*/hard_filter.py' '*/summarizer.py' '*/flattener.py' '*/registry.py'`
  must come back empty.
- **No dependency upgrades.** Pins stay at fastapi 0.111.0, uvicorn 0.29.0, pydantic 2.7.1,
  pydantic-settings 2.2.1, httpx 0.27.0, pytest 8.2.0, pytest-asyncio 0.23.6. A suite that
  fails only on Python 3.12 gets reported, not patched by bumping a library.
- **Python 3.12 everywhere** — containers already are; local venvs get rebuilt to match.
- **No git history rewrite.** Section 01 is `git rm --cached` + `.gitignore` only.
- **Mock fixtures stay tracked.** `outputs/run_mock_test/**` and `outputs/dedup_registry.json`
  are test inputs, not run output.

---

## Repo facts worth knowing before you start

Verified against the working tree; several contradict the source plan.

- **Tracked files: 4235.** After Section 01: **218**. Junk is 4017 files (3945 venv, 1773 of
  the 1845 tracked `__pycache__` entries live inside that venv).
- **Venv state is inconsistent, not uniformly stale.** `config`, `enrichment`, `filtering`
  have `.venv/` on Python 3.14.7; `dedup` has a *tracked* `venv/` on 3.12.13; `scraping`,
  `storage`, `reporting` have none. The real drift evidence is bytecode: 173 `cpython-314`
  `.pyc` vs 5 `cpython-312`.
- **Test scaffolding is inconsistent.** Only 3 of 7 services have `pytest.ini` (config,
  dedup, filtering); only 1 has `conftest.py` (scraping); `asyncio_mode = auto` exists in
  2 of 7, so the explicit `@pytest.mark.asyncio` marker is load-bearing elsewhere.
- **No service exposes `/health`.** `grep -rn '"/health"'` is empty repo-wide.
- **`curl` exists in 2 of 7 service images** (scraping, enrichment install it). The
  `python -c` urllib healthcheck is still the right choice, for uniformity.
- **Mock fixture funnel:** `scraped 6 → enriched 5 → scored 4 → deduped 3 → stored 3`;
  `leads.csv` has 4 data rows and `summary.json['top_leads']` has length 4. A
  `TOP_LEADS_COUNT` of 10 and 15 slice identically here — that setting cannot be proven by
  the mock run alone.
- **scraping-service and enrichment-service both bundle their own Chromium**
  (`playwright install chromium --with-deps`), so obscura is technically optional — at the
  cost of its stealth work. Kept deliberately; see Section 03's notes.
- **Stealth is not the scraper's real problem.** LinkedIn company search and Crunchbase gate
  on *authentication*, not fingerprinting. No browser engine fixes an auth wall.
- **enrichment-service never touches Obscura or any LLM.** It declares `obscura_host`,
  `obscura_port`, `ollama_host`, `ollama_model` and reads none of them; its Dockerfile runs
  `playwright install chromium`, so it drives its own bundled browser. Compose also passes it
  `OLLAMA_PORT`, which was never even declared as a field.
- **`.env.example:1` is malformed** — `ss Set to "openai"…` lost its leading `#`.
- **`docs/S07_reporting.md:158,241`** still document the top-leads default as 15.
