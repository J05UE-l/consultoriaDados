# 03 — Build Obscura from the repo's pinned Dockerfile

**Pain rank:** 3 of 7 · **Effort:** 15 min if the pinned release still downloads, otherwise stop-and-escalate · **Risk:** med (the build depends on an external GitHub release that currently 404s) · **Touches:** `docker-compose.yml` (the `obscura` service block only). `obscura/Dockerfile` is read, not edited.

## The Issue

`docker-compose.yml` runs the browser engine from a third-party Docker Hub image with a floating tag:

```yaml
  obscura:
    image: h4ckf0r0day/obscura:latest
    ports:
      - "9222:9222"
    command: ["obscura", "serve", "--port", "9222", "--stealth"]
```

Meanwhile the repo already ships `obscura/Dockerfile`, which nobody builds. That Dockerfile:

- starts from `debian:bookworm-slim`;
- installs `ca-certificates`, `curl`, `unzip`;
- downloads a **version-pinned** release asset — `https://github.com/tomp2p/obscura/releases/download/v0.3.0/obscura-x86_64-unknown-linux-gnu.zip` — unzips it to `/usr/local/bin/obscura` and marks it executable;
- `EXPOSE 9222`;
- ends with `CMD ["obscura", "serve", "--port", "9222", "--stealth"]`.

That `CMD` is byte-for-byte the same command the compose file overrides. So the `command:` line in compose is pure redundancy once we build locally.

**The fix (already decided — do not re-litigate it):** point the `obscura` service at `build: ./obscura`, delete the redundant `command:` override, and keep the v0.3.0 pin exactly as written in the Dockerfile.

**Who consumes Obscura.** Only **scraping-service** actually talks to it, and it does so over **WebSocket CDP** — not HTTP. `scraping-service/browser.py`:

```python
self._cdp_url = f"ws://{obscura_host}:{obscura_port}"
...
self._browser = await self._pw.chromium.connect_over_cdp(self._cdp_url)
```

so Playwright's `connect_over_cdp` is handed `ws://obscura:9222` directly, built from `OBSCURA_HOST` / `OBSCURA_PORT` (defaults in `scraping-service/config.py`: `obscura`, `9222`).

**enrichment-service does NOT connect to Obscura**, despite what the compose env block and the hardening plan imply. It declares `obscura_host` / `obscura_port` in `enrichment-service/config.py`, but no code in that service reads those settings — `grep -rn obscura enrichment-service` returns only `config.py` and unrelated Playwright imports, and `enrichment-service/Dockerfile` runs `playwright install chromium --with-deps`, i.e. it drives its own bundled Chromium. Treat enrichment's `OBSCURA_*` vars as dead config. Do not remove them in this task — that is a separate decision.

## Why It Hurts

1. **Supply chain.** `h4ckf0r0day/obscura:latest` is an unpinned image from an unaffiliated Docker Hub account, and it is the browser that renders untrusted third-party pages for the whole pipeline. `:latest` re-resolves on every `docker compose pull` / fresh host, so the binary executing inside your network can change without a single line of repo change and with no digest to audit. A compromised or silently-updated tag on a *scraping browser* is the highest-value place in this stack to hide something: it sees every target URL, every page body, and sits on your Docker network next to seven services holding Apollo/Hunter/BuiltWith API keys. Building from the repo Dockerfile replaces "whatever that account pushed most recently" with "release v0.3.0, named in git, reviewable in a diff".
2. **Reproducibility.** Two operators cloning today can get different Obscura builds. Bug reports become unpinnable ("works on my machine" is literally true).
3. **Dead code that looks alive.** `obscura/Dockerfile` is documented in `docs/project_overall.md` as the way Obscura is built. It isn't. Anyone who edits it to fix a browser problem changes nothing at runtime and loses time discovering that.
4. **Blocks Issue 04.** The healthcheck work in Issue 04 probes Obscura on 9222. It must probe the image we actually run, and it needs `curl` present in that image — which the repo Dockerfile guarantees and the third-party image does not.

## Before You Start

- Docker Compose v2 (`docker compose version` → v2.x). Compose v1 (`docker-compose`) is not supported by these commands.
- Run everything from the repo root (the directory containing `docker-compose.yml`).
- Network access to `github.com` from the machine doing the build. If you are behind a proxy that blocks GitHub release downloads, the build cannot succeed — fix that first.
- Know your CPU architecture: `uname -m`. The pinned asset is `x86_64` only. See Notes & Gotchas if you get `aarch64` / `arm64`.
- Take a copy of the file you will edit, so Rollback is trivial:

```bash
cp docker-compose.yml /tmp/docker-compose.yml.bak
```

Expected: no output; `/tmp/docker-compose.yml.bak` exists.

- **Heads-up before you spend time:** at the time this manual was written (2026-08-21) the pinned release URL returned **404**, and so did the repository page `https://github.com/tomp2p/obscura`. Step 1 exists to make you confirm that for yourself, right now, before you touch anything.

## Steps

### Step 1 — Verify the pinned release URL still resolves

Do this first. Everything after it is wasted effort if this fails.

```bash
curl -sIL -o /dev/null -w "%{http_code} %{url_effective}\n" \
  "https://github.com/tomp2p/obscura/releases/download/v0.3.0/obscura-x86_64-unknown-linux-gnu.zip"
```

Expected (good case): `200 https://objects.githubusercontent.com/...` — the URL redirects to GitHub's asset CDN and answers `200`. Any `200` on a `objects.githubusercontent.com`/`release-assets` URL means the asset is downloadable; proceed to Step 2.

Expected (observed on 2026-08-21): `404 https://github.com/tomp2p/obscura/releases/download/v0.3.0/obscura-x86_64-unknown-linux-gnu.zip`.

If you get `404`, also check whether the repository itself still exists:

```bash
curl -sI -o /dev/null -w "%{http_code}\n" "https://github.com/tomp2p/obscura"
```

Expected: `200` if the repo exists (then only the release/asset name moved), `404` if the whole repo is gone or renamed (observed: `404`).

**If either check fails: STOP HERE.** Do not edit `docker-compose.yml`, do not run a build, and do not go shopping for a different version tag or a different fork. Choosing a new Obscura source or version is a decision with a security review attached — it is not a fix you improvise mid-task. Escalate with exactly these facts:

- the two HTTP status codes you got, and the date/time;
- the Dockerfile line that pins the URL (`obscura/Dockerfile`, the `curl -L -o /tmp/obscura.zip` block);
- the question the decision-maker must answer: *which Obscura source and version do we pin to, and who reviewed it?*

Until that is answered, the correct state of the repo is the current one: compose keeps using `h4ckf0r0day/obscura:latest` and this issue stays open. Leaving a known-unpinned image running is worse than a broken build, but a build that cannot produce an image is not a fix either — say so plainly in the escalation so the tradeoff is visible.

### Step 2 — Apply the compose change

Only if Step 1 returned `200`. Edit the `obscura` block near the bottom of `docker-compose.yml`. Before / after diff of the real YAML:

```diff
   obscura:
-    image: h4ckf0r0day/obscura:latest
+    build: ./obscura
     ports:
       - "9222:9222"
-    command: ["obscura", "serve", "--port", "9222", "--stealth"]
 
   ollama:
     image: ollama/ollama:latest
```

Resulting block, in full:

```yaml
  obscura:
    build: ./obscura
    ports:
      - "9222:9222"
```

Expected: `git diff -- docker-compose.yml` shows exactly three changed lines (one `-`/`+` pair for the image→build swap, one deleted `command:` line) and nothing else. Leave the `ollama` service, the `version:` key, `depends_on`, and every other block untouched — `version:` removal and healthchecks belong to Issue 04.

### Step 3 — Validate the compose file parses and resolves the build context

```bash
docker compose config | sed -n '/^  obscura:/,/^  ollama:/p'
```

Expected output (the absolute path will be your repo path):

```yaml
  obscura:
    build:
      context: /home/rafa/Work/consultoriaDados/prospectingBot/obscura
      dockerfile: Dockerfile
    networks:
      default: null
    ports:
      - mode: ingress
        target: 9222
        published: "9222"
        protocol: tcp
```

Key things to see: a `build.context` ending in `/obscura`, **no** `image:` key, and **no** `command:` key. You will also see warnings about unset `LLM_API_KEY` / `APOLLO_API_KEY` / etc. and about the obsolete `version` attribute — all pre-existing and unrelated; ignore them here.

### Step 4 — Build only the obscura image

```bash
docker compose build obscura
```

Expected: the `curl -L -o /tmp/obscura.zip` layer succeeds and the build ends with something like `naming to docker.io/library/prospectingbot-obscura` / `Successfully built`. Confirm the binary landed:

```bash
docker compose run --rm --no-deps --entrypoint sh obscura -c 'ls -l /usr/local/bin/obscura && obscura --version'
```

Expected: an executable file listing (`-rwxr-xr-x ... /usr/local/bin/obscura`) and a version string. If `--version` is not a supported flag, a usage/help message is also acceptable — you are only proving the binary exists and runs. `Exec format error` here means an architecture mismatch: see Notes & Gotchas.

If the build fails at the `curl` layer with an HTML error page or a zero-byte zip (`unzip: cannot find or open /tmp/obscura.zip`), the release disappeared between Step 1 and now — go back to Step 1's escalation path.

### Step 5 — Start obscura alone and find out which CDP path actually answers

The Issue 04 plan *assumes* `http://localhost:9222/json/version` answers. Confirm it instead of trusting it — Obscura is not Chrome, and it may expose CDP over WebSocket only.

```bash
docker compose up -d obscura
docker compose ps obscura
```

Expected: state `running` (or `Up`). If it exits immediately, get the reason before anything else: `docker compose logs obscura`.

Now probe each candidate path from the host and record every status code:

```bash
for p in /json/version /json /; do
  printf '%-14s -> ' "$p"
  curl -s -o /dev/null -w "%{http_code}\n" --max-time 5 "http://localhost:9222$p" || echo "no HTTP response"
done
```

Expected: one of three outcomes.

- `/json/version -> 200` — the plan's assumption holds. This is the path Issue 04's healthcheck uses.
- `/json/version -> 404` but `/json -> 200` — record `/json` as the healthcheck path and tell whoever does Issue 04 to change it there.
- all three print `000` or `no HTTP response` — Obscura serves **no** HTTP endpoint on 9222, only a raw WebSocket. HTTP-based healthchecks are then wrong by construction; use the TCP fallback below.

See the actual response body for whichever path answered, so you know it is really CDP and not an error page:

```bash
curl -s --max-time 5 http://localhost:9222/json/version; echo
```

Expected (if it answers): a JSON object containing keys such as `webSocketDebuggerUrl` / `Browser`. Anything HTML is not CDP.

**Fallback probe when no HTTP path answers** — a TCP-level liveness check, runnable from the host and, more importantly, from inside the container (the image ships no `nc`, but this is pure shell + `/dev/tcp` under `bash`… which slim Debian also lacks, so use Python from the host and let Issue 04 use `curl`-free logic):

```bash
python3 -c "import socket,sys; s=socket.create_connection(('127.0.0.1',9222),timeout=3); s.close(); print('9222 accepting TCP')" || echo "9222 refused"
```

Expected: `9222 accepting TCP`.

**Write down what you found.** Add one line to your PR/handover note, e.g. `Obscura CDP probe: /json/version -> 200` or `Obscura CDP probe: no HTTP on 9222, TCP-only`. Issue 04's healthcheck must use the same answer; a healthcheck pointed at a 404 marks the container permanently unhealthy and, once `depends_on: condition: service_healthy` lands, blocks the whole pipeline from starting.

### Step 6 — Prove scraping-service's real connection scheme works

The consumer uses WebSocket CDP, so the definitive test is a Playwright `connect_over_cdp`, not `curl`. Run it from inside scraping-service's own image, on the compose network, where the hostname is `obscura` (not `localhost`):

```bash
docker compose run --rm --entrypoint python scraping-service -c "
import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as pw:
        b = await pw.chromium.connect_over_cdp('ws://obscura:9222')
        print('connected over CDP:', b.version)
        await b.close()

asyncio.run(main())
"
```

Expected: `connected over CDP: <some version string>` and exit code 0. A timeout or `Target page, context or browser has been closed` means the CDP endpoint is not speaking the protocol Playwright 1.44 expects — record the exact error and escalate; do not start editing `browser.py` in this task.

### Step 7 — Stop what you started

```bash
docker compose stop obscura && docker compose rm -f obscura
```

Expected: `Stopped`/`Removed` for the obscura container, and `docker compose ps` no longer lists it. Port 9222 must be free again — other work in this repo may need it.

## Verification

Run all four; all four must pass before you call this done.

```bash
# 1. compose no longer references the third-party image anywhere
grep -n "h4ckf0r0day" docker-compose.yml; echo "exit=$?"
```

Expected: no matching lines and `exit=1` (grep found nothing).

```bash
# 2. the obscura block is exactly build + ports
sed -n '/^  obscura:/,/^  ollama:/p' docker-compose.yml
```

Expected:

```yaml
  obscura:
    build: ./obscura
    ports:
      - "9222:9222"

  ollama:
```

No `image:`, no `command:`.

```bash
# 3. compose still resolves for the whole project, not just obscura
docker compose config >/dev/null && echo "compose OK"
```

Expected: `compose OK` (warnings about unset API keys and the obsolete `version` key are fine).

```bash
# 4. the pin is still v0.3.0 and untouched
grep -n "releases/download" obscura/Dockerfile
```

Expected: the single line containing `v0.3.0` and `obscura-x86_64-unknown-linux-gnu.zip`. If this changed, someone bumped the pin — that is out of scope for this issue.

Also confirm the diff is scoped:

```bash
git diff --stat
```

Expected: `docker-compose.yml` only, roughly `1 file changed, 1 insertion(+), 2 deletions(-)`.

## Rollback

Restore the file and forget the local image:

```bash
cp /tmp/docker-compose.yml.bak docker-compose.yml
git diff -- docker-compose.yml
```

Expected: empty diff — you are back on `h4ckf0r0day/obscura:latest` with the `command:` override.

Or, without the backup:

```bash
git checkout -- docker-compose.yml
```

Expected: empty `git diff -- docker-compose.yml`.

If you built the image and want it gone:

```bash
docker compose stop obscura 2>/dev/null; docker compose rm -f obscura 2>/dev/null
docker image rm prospectingbot-obscura
```

Expected: `Untagged`/`Deleted` lines. If the image name differs on your machine, find it with `docker images | grep obscura`. Nothing else in the stack depends on that image existing, so removal is safe.

## Notes & Gotchas

- **The pin is currently unreachable.** Verified 2026-08-21: both the asset URL and `https://github.com/tomp2p/obscura` return `404`. Unless that changed, Step 4 *will* fail and the honest outcome of this task is an escalation, not a merged diff. Meanwhile `h4ckf0r0day/obscura:latest` does still exist on Docker Hub — which is exactly the trap: the insecure path keeps working while the secure one is broken. Do not let that pressure you into unpinning again by reflex; escalate and let someone decide.
- **Do not guess a replacement version.** Not `v0.3.1`, not `latest`, not a fork that looks similar. An arbitrary GitHub release of a stealth browser is the same class of unvetted third-party binary this task exists to remove.
- **Architecture: the asset is `x86_64` only.** On Apple Silicon or any arm64 host (`uname -m` → `arm64`/`aarch64`) the build either fails or produces a binary that dies with `exec format error`. Two options, in order of preference:
  1. Build and run under emulation, forcing the platform explicitly — add `platform: linux/amd64` to the `obscura` service block in compose (and expect a real performance hit under QEMU, which matters for a browser).
  2. Find a published `aarch64-unknown-linux-gnu` asset for the *same* v0.3.0 release and add an arch-conditional download to `obscura/Dockerfile`. That changes the Dockerfile, so it is a separate, reviewed change — not something to slip into this task.
     Either way, record which one you used; a mixed fleet where x86 operators run native and arm operators run emulated will produce differently-behaving scrapes.
- **Build time and caching.** The `apt-get install` and the release download are two separate layers; a rebuild after an unrelated compose change reuses both. `docker compose build --no-cache obscura` re-downloads the release — that is also the quickest way to notice the upstream asset has vanished.
- **`localhost` vs `obscura`.** From the host, the CDP port is `localhost:9222` (published). From another container on the compose network, it is `obscura:9222`. Probing the wrong one gives a misleading "connection refused"; scraping-service uses the container hostname via `OBSCURA_HOST=obscura`.
- **Keep the port publish.** `9222:9222` is only needed for host-side debugging and probes, and it exposes a remote-control browser port on your machine. It is out of scope to remove here, but flag it if you are hardening for anything beyond a dev laptop.
- **Do not add a healthcheck, `restart:`, or remove `version:` in this task.** All three belong to Issue 04. Keeping this diff to three lines is what makes it reviewable as a supply-chain change.
- **`enrichment-service`'s `OBSCURA_HOST`/`OBSCURA_PORT` are unused** (see The Issue). If enrichment ever appears to break "because of Obscura", it is not because of Obscura — it drives its own Chromium installed in its own image.
