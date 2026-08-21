# 03 — Obscura: pin the official image, delete the fictional Dockerfile

**Pain rank:** 3 of 7 · **Effort:** ~15 min · **Risk:** Low · **Touches:** `docker-compose.yml`, `obscura/Dockerfile` (deleted)

> **Status: APPLIED 2026-08-21.** This section documents a fix that has already landed on
> `develop`. It is kept as the record of what changed and why, and as the rollback path.
> The original framing of this issue ("replace the risky third-party image with our own
> pinned build") was based on three wrong facts — see *What We Got Wrong* below.

## The Issue

`docker-compose.yml` ran obscura as:

```yaml
  obscura:
    image: h4ckf0r0day/obscura:latest
    command: ["obscura", "serve", "--port", "9222", "--stealth"]
```

and the repo also carried an unused `obscura/Dockerfile` that claimed to build the same
binary from source. Three defects, in increasing severity:

1. **`obscura/Dockerfile` was fiction.** It pointed at `github.com/tomp2p/obscura`
   (wrong org — 404), release `v0.3.0` (does not exist; latest is v0.2.0), and asset
   `obscura-x86_64-unknown-linux-gnu.zip` (real assets are `.tar.gz`, named
   `obscura-x86_64-linux-no-render-stealth.tar.gz` and similar). Three wrong facts in one
   URL. It had clearly never been built.
2. **The `command:` override was broken, so the container could not start.** The image's
   ENTRYPOINT is `/obscura`, so `command: ["obscura", "serve", …]` passed `obscura` as a
   subcommand. The container exited immediately with
   `error: unrecognized subcommand 'obscura'`. Verified by running it.
3. **`:latest` was unpinned**, so the browser engine underneath the scraper could change
   without a commit.

## Why It Hurts

Defect 2 means the scraping stage could never have worked on a clean stack: obscura dies at
startup, and `scraping-service` fails at `connect_over_cdp` with a connection error that
reads like an application bug. Defect 1 means the apparent escape hatch ("just build it
ourselves") did not exist. Defect 3 means even a working setup was not reproducible.

## What We Got Wrong

The original audit called `h4ckf0r0day/obscura` a "third-party image" and treated the local
Dockerfile as the trustworthy path. Backwards:

- `github.com/h4ckf0r0day/obscura` **is** the upstream project — Apache-2.0, Rust, V8,
  full CDP, `--stealth` built in. The Docker Hub image is published by that same account,
  so it is the **official** image.
- `tomp2p/obscura` does not exist. The Dockerfile, not the image, was the untrusted artifact.
- Upstream is active: 11 published tags, v0.1.3 (2026-05-13) → v0.2.0 (2026-08-08).

So the fix inverted: keep the official image, pin it by digest, and delete the Dockerfile.

## Before You Start

- Docker with network access to Docker Hub.
- Nothing else bound to port 9222 (`ss -ltnp | grep 9222` should be empty).
- No other stack member needs to be running; obscura has no dependencies.

## Steps

### Step 1 — Verify the digest resolves before pinning it

```bash
docker pull h4ckf0r0day/obscura@sha256:78c99ac89d010d444d96d85c183a2db912c41f807b7807d697df98ab7e4bd3c2
```

**Expected:** `Status: Downloaded newer image for h4ckf0r0day/obscura@sha256:78c99ac8…`.
That digest is tag `0.2.0` (and `latest` as of 2026-08-08). If the pull fails, stop — do not
fall back to `:latest`.

### Step 2 — Read the image's real entrypoint

```bash
docker image inspect h4ckf0r0day/obscura@sha256:78c99ac89d010d444d96d85c183a2db912c41f807b7807d697df98ab7e4bd3c2 \
  --format 'Entrypoint={{.Config.Entrypoint}} Cmd={{.Config.Cmd}}'
```

**Expected:** `Entrypoint=[/obscura] Cmd=[serve --port 9222 --host 0.0.0.0]`.

This is the whole bug in defect 2: the entrypoint is already the binary, so a `command:`
must begin at the subcommand (`serve`), never repeat `obscura`. Note also that the image's
own default `Cmd` sets `--host 0.0.0.0` — obscura's built-in default is `127.0.0.1`, which
is unreachable from sibling containers, so any override **must** keep `--host 0.0.0.0`.

### Step 3 — Confirm `--stealth` is a real `serve` flag

```bash
docker run --rm h4ckf0r0day/obscura@sha256:78c99ac89d010d444d96d85c183a2db912c41f807b7807d697df98ab7e4bd3c2 \
  serve --help
```

**Expected:** among the options, `--stealth  Enable stealth mode (consistent browser
fingerprint, and with the 'stealth' build feature, TLS impersonation plus tracker
blocking)`. Also note `--allow-private-network` exists and that loopback is **blocked by
default** — that matters for Issue 04's healthcheck.

### Step 4 — Apply the compose change

```diff
   obscura:
-    image: h4ckf0r0day/obscura:latest
+    # Official upstream image (github.com/h4ckf0r0day/obscura), pinned by digest = v0.2.0.
+    # ENTRYPOINT is /obscura, so the command starts at the subcommand — NOT "obscura serve".
+    # --host 0.0.0.0 is required; obscura defaults to 127.0.0.1 and would be unreachable.
+    image: h4ckf0r0day/obscura@sha256:78c99ac89d010d444d96d85c183a2db912c41f807b7807d697df98ab7e4bd3c2
     ports:
       - "9222:9222"
-    command: ["obscura", "serve", "--port", "9222", "--stealth"]
+    command: ["serve", "--port", "9222", "--host", "0.0.0.0", "--stealth"]
```

**Expected:** `docker compose config >/dev/null` exits 0 (an obsolete-`version` warning on
stderr is expected until Issue 04 removes that key).

### Step 5 — Delete the fictional Dockerfile

```bash
git rm obscura/Dockerfile
rmdir obscura 2>/dev/null || true
```

**Expected:** `obscura/` is gone. Nothing referenced it — `grep -rn 'obscura/Dockerfile\|build: ./obscura' --exclude-dir=.git .`
returns only documentation hits.

### Step 6 — Start it and confirm it stays up

```bash
docker compose up -d obscura
sleep 6
docker compose ps obscura
docker compose logs obscura | tail -5
```

**Expected:** status `Up`, not `Exited`. Before this fix the same command produced
`error: unrecognized subcommand 'obscura'` and an immediate exit.

### Step 7 — Confirm the CDP surface

```bash
for p in /json/version /json /json/list; do
  printf "%-14s -> " "$p"; curl -s -o /dev/null -w "%{http_code}\n" --max-time 5 http://localhost:9222$p
done
curl -s http://localhost:9222/json/version
```

**Expected:** all three return `200`, and `/json/version` prints:

```json
{
  "Browser": "Chrome/145.0.0.0",
  "Protocol-Version": "1.3",
  "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",
  "V8-Version": "14.5.0.0",
  "WebKit-Version": "537.36",
  "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser"
}
```

Record `/json/version` — Issue 04's healthcheck uses this exact path.

### Step 8 — Confirm the client URL form the code already uses is correct

`scraping-service/browser.py` builds `ws://{obscura_host}:{obscura_port}` — no path — and
passes it to `chromium.connect_over_cdp()`. Upstream's README documents exactly that form
for Playwright (`endpointURL: 'ws://127.0.0.1:9222'`), while Puppeteer needs the longer
`ws://127.0.0.1:9222/devtools/browser`. **No code change is needed**; do not "fix"
`browser.py` to append `/devtools/browser` — that is the Puppeteer form and would break
Playwright.

### Step 9 — Stop the container and commit

```bash
docker compose down
git add docker-compose.yml
git commit -m "fix(obscura): pin official image by digest, repair broken command, drop fictional Dockerfile"
```

## Verification

```bash
# 1. no floating tag and no phantom build context remain
grep -n 'obscura' docker-compose.yml
#    expect: image pinned by @sha256:, command starting at "serve", no "build:"

# 2. the fictional Dockerfile is gone from the tree and the index
test ! -e obscura/Dockerfile && git ls-files obscura | wc -l    # expect 0

# 3. compose still parses
docker compose config >/dev/null && echo OK

# 4. container survives startup and serves CDP
docker compose up -d obscura && sleep 6
docker compose ps obscura                                        # expect Up
curl -fsS http://localhost:9222/json/version >/dev/null && echo "CDP OK"
docker compose down
```

## Rollback

Not yet committed:

```bash
git checkout -- docker-compose.yml
git checkout HEAD -- obscura/Dockerfile
```

Already committed:

```bash
git revert <commit>
```

Rolling back restores a container that **cannot start** (defect 2). If you need the old
behaviour for comparison, run the image with its own default command instead:

```bash
docker run --rm -p 9222:9222 h4ckf0r0day/obscura@sha256:78c99ac8…   # no command override
```

## Notes & Gotchas

- **Keeping the pin current.** The digest freezes the engine. To move to a newer release,
  read the new digest from `https://hub.docker.com/v2/repositories/h4ckf0r0day/obscura/tags`
  and update the one line — deliberately, in a commit, not implicitly via `:latest`.
- **The image is distroless.** No shell, no curl, no wget; the only executable is
  `/obscura`. `docker compose exec obscura sh` fails with
  `exec: "sh": executable file not found in $PATH`. This is why Issue 04's obscura
  healthcheck uses `/obscura fetch --allow-private-network …` instead of curl.
- **Loopback is blocked by default** (obscura's SSRF fix). Any in-container self-probe needs
  `--allow-private-network`, or it fails with
  `Access to private/internal IP address 127.0.0.1 is not allowed` while the server is
  perfectly healthy.
- **enrichment-service does not use obscura at all.** It declares `obscura_host` /
  `obscura_port` in `enrichment-service/config.py` and reads neither; its Dockerfile runs
  `playwright install chromium --with-deps`, so it drives its own bundled browser. Its
  compose `OBSCURA_*` env and its `depends_on: obscura` are both dead weight. Left in place
  deliberately — removing them is Issue 05's kind of change, not this one's.
- **scraping-service also bundles its own Chromium** (`playwright install chromium
  --with-deps` in its Dockerfile), so obscura is technically optional: `browser.py` could
  call `chromium.launch()` instead of `connect_over_cdp()` and the obscura container could
  be deleted. That trades obscura's stealth work (consistent Chrome 145 identity across
  TLS/JS/WebGL, tracker blocking) for vanilla headless Chromium, against Google SERP,
  LinkedIn and Crunchbase. Not recommended, but it is the escape hatch if obscura ever goes
  unmaintained.
- **Obscura is young and single-maintainer** (first tag 2026-05-13). The digest pin is the
  mitigation: nothing changes underneath you without a commit.
- **Stealth is not the scraper's real problem.** `linkedin.com/search/results/companies` and
  Crunchbase both gate on **authentication**, not fingerprinting. No browser engine fixes an
  auth wall. If the LinkedIn and Crunchbase adapters come back empty, do not blame obscura —
  that is a data-acquisition-strategy question (Apollo's API, which this project already
  pays for, does company search directly).
