# Prospecting Bot — Runbook

> How to run, test, and debug the full B2B lead prospecting pipeline.

---

## Table of Contents

1. [Choose Your Mode](#choose-your-mode)
2. [Prerequisites](#prerequisites)
3. [Configuration](#configuration)
4. [Mode A: Docker Full Pipeline](#mode-a-docker-full-pipeline)
5. [Mode B: Docker with Mock Data](#mode-b-docker-with-mock-data-no-api-keys-needed)
6. [Mode C: Local Development](#mode-c-local-development)
7. [LLM Provider Setup](#llm-provider-setup)
8. [Service Reference](#service-reference)
9. [Trigger API](#trigger-api)
10. [File Outputs](#file-outputs)
11. [Troubleshooting](#troubleshooting)

---

## Choose Your Mode

| Mode | When to use | External APIs | Docker | Time to first result |
|---|---|---|---|---|
| **A. Docker Full** | Production runs with live scraping | Required | Yes | ~5–15 min |
| **B. Docker Mock** | Testing outputs without APIs | Not needed | Yes | ~10 sec |
| **C. Local Dev** | Iterating on one service | Optional | No | ~30 sec |

---

## Prerequisites

- Docker 27+ and Docker Compose v2
- Python 3.12+ (for local dev only)
- ~10 GB disk space if using local Ollama LLM

---

## Configuration

Copy the template and fill in your keys:

```bash
cp .env.example .env
```

### Minimal `.env` for external LLM (recommended for first run)

```bash
# External LLM — no local Ollama needed
LLM_PROVIDER=openai
LLM_API_KEY=sk-your-openai-key-here
LLM_MODEL=gpt-4o-mini

# Enrichment APIs (optional for mock data, required for live runs)
APOLLO_API_KEY=your_apollo_key_here
HUNTER_API_KEY=your_hunter_key_here
BUILTWITH_API_KEY=your_builtwith_key_here
```

### Required for live enrichment

| Variable | Source | Required for Mode A |
|---|---|---|
| `APOLLO_API_KEY` | [Apollo.io](https://apollo.io) | Yes |
| `HUNTER_API_KEY` | [Hunter.io](https://hunter.io) | Yes |
| `BUILTWITH_API_KEY` | [BuiltWith](https://builtwith.com) | Yes |

### Required for external LLM

| Variable | Default | Required when | Description |
|---|---|---|---|
| `LLM_PROVIDER` | `ollama` | always | `ollama` or `openai` |
| `LLM_API_KEY` | — | `LLM_PROVIDER=openai` | Your API key from OpenAI, Groq, Together, etc. |
| `LLM_BASE_URL` | — | optional | Custom endpoint (Groq, Together, local proxy) |
| `LLM_MODEL` | `qwen2.5:14b` | always | Model name for chosen provider |

> **Tip:** Using an external LLM (`openai`) skips the ~10 GB Ollama download and often runs faster. See [LLM Provider Setup](#llm-provider-setup) for Groq, Together, and other options.

---

## Mode A: Docker Full Pipeline

Runs the entire stack with live scraping, enrichment, scoring, and storage.

### 1. Start everything

```bash
docker compose up --build
```

### 2. Pull the LLM (first run only — Ollama users only)

> **Skip this step if you set `LLM_PROVIDER=openai` in `.env`.** The pipeline will use your external API key instead.

```bash
docker compose exec ollama ollama pull qwen2.5:14b
```

### 3. Trigger a run

```bash
curl -X POST http://localhost:8000/config/run \
  -H "Content-Type: application/json" \
  -d @inputs/run_config_example.json
```

The pipeline auto-triggers downstream services. Monitor with:

```bash
docker compose logs -f
```

### 4. Collect results

```bash
ls outputs/run_*/
# leads.csv       ← ranked leads
# contacts.csv    ← outreach list
# summary.json    ← run stats
```

---

## Mode B: Docker with Mock Data (no API keys needed)

Use the pre-built mock run to test downstream services without hitting any external APIs.

### 1. Start only the services you want to test

```bash
# Test storage + reporting
docker compose up storage-service reporting-service
```

### 2. Trigger with the mock `run_id`

```bash
curl -X POST http://localhost:8005/store/run \
  -H "Content-Type: application/json" \
  -d '{"run_id": "run_mock_test"}'

curl -X POST http://localhost:8006/report/run \
  -H "Content-Type: application/json" \
  -d '{"run_id": "run_mock_test"}'
```

### 3. Inspect the mock data

```bash
cat outputs/run_mock_test/leads.csv
cat outputs/run_mock_test/summary.json
```

The mock folder contains 6 representative records covering HOT, WARM, COLD, and drop scenarios. See `inputs/MOCK_DATA_README.md` for the full data map.

---

## Mode C: Local Development

Run a single service directly with Python for rapid iteration.

### Example: filtering-service

```bash
cd filtering-service
pip install -r requirements.txt

export OUTPUT_BASE_PATH=../outputs
export LLM_PROVIDER=ollama
export OLLAMA_HOST=localhost
export OLLAMA_PORT=11434
export DEDUP_SERVICE_URL=http://localhost:8004

uvicorn main:app --port 8003 --reload
```

### Run tests for one service

```bash
cd filtering-service
pytest tests/ -q
```

### Run tests for all services

```bash
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service; do
  echo "=== $svc ==="
  (cd $svc && pytest tests/ -q)
done
cd reporting-service && pytest ../tests/ -q
```

---

## LLM Provider Setup

The pipeline needs an LLM for two tasks:
- **Scraping**: extracting structured company data from raw HTML
- **Filtering**: scoring niche fit when the niche is not an exact string match

### Option 1: Local Ollama (default)

```bash
# .env
LLM_PROVIDER=ollama
LLM_MODEL=qwen2.5:14b
```

No external dependencies. The `ollama` container in `docker-compose.yml` handles everything.

### Option 2: OpenAI

```bash
# .env
LLM_PROVIDER=openai
LLM_API_KEY=sk-your-key
LLM_MODEL=gpt-4o-mini
```

### Option 3: Groq (fast, cheap)

```bash
# .env
LLM_PROVIDER=openai
LLM_API_KEY=gsk-your-key
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama3-8b-8192
```

### Option 4: Together AI

```bash
# .env
LLM_PROVIDER=openai
LLM_API_KEY=your-together-key
LLM_BASE_URL=https://api.together.xyz/v1
LLM_MODEL=meta-llama/Llama-3-8b
```

### Switching providers

1. Edit `.env`
2. Restart the LLM-consuming services:

```bash
docker compose restart scraping-service filtering-service
```

> **Note:** The `ollama` container can stay running even when unused. It consumes minimal resources when idle.

---

## Service Reference

| Service | Port | Internal URL | Depends on |
|---|---|---|---|
| Config | `8000` | `http://config-service:8000` | — |
| Scraping | `8001` | `http://scraping-service:8001` | Obscura, Ollama¹ |
| Enrichment | `8002` | `http://enrichment-service:8002` | Obscura, Ollama¹, Apollo, Hunter, BuiltWith |
| Filtering | `8003` | `http://filtering-service:8003` | Ollama¹ |
| Deduplication | `8004` | `http://dedup-service:8004` | — |
| Storage | `8005` | `http://storage-service:8005` | — |
| Reporting | `8006` | `http://reporting-service:8006` | — |
| Obscura | `9222` | `ws://obscura:9222` | — |
| Ollama | `11434` | `http://ollama:11434` | — |

¹ Only when `LLM_PROVIDER=ollama`

---

## Trigger API

Every service exposes `POST /{service}/run` with a JSON body `{ "run_id": "..." }`.

### Full pipeline (entry point)

```bash
curl -X POST http://localhost:8000/config/run \
  -H "Content-Type: application/json" \
  -d @inputs/run_config_example.json
```

### Individual stages (for testing)

```bash
curl -X POST http://localhost:8001/scrape/run -H "Content-Type: application/json" -d '{"run_id": "run_mock_test"}'
curl -X POST http://localhost:8002/enrich/run -H "Content-Type: application/json" -d '{"run_id": "run_mock_test"}'
curl -X POST http://localhost:8003/filter/run -H "Content-Type: application/json" -d '{"run_id": "run_mock_test"}'
curl -X POST http://localhost:8004/dedup/run  -H "Content-Type: application/json" -d '{"run_id": "run_mock_test"}'
curl -X POST http://localhost:8005/store/run  -H "Content-Type: application/json" -d '{"run_id": "run_mock_test"}'
curl -X POST http://localhost:8006/report/run -H "Content-Type: application/json" -d '{"run_id": "run_mock_test"}'
```

---

## File Outputs

Each run creates a folder under `outputs/{run_id}/`:

```
outputs/run_001/
├── run_config.json          ← validated input config
├── raw_records.jsonl        ← scraping output
├── enriched_records.jsonl   ← enrichment output
├── scored_records.jsonl     ← filtering output
├── deduped_records.jsonl    ← deduplication output
├── dropped_records.jsonl    ← cumulative drops
├── leads.csv                ← final ranked leads
├── contacts.csv             ← outreach contact list
└── summary.json             ← run statistics
```

Cross-run deduplication state lives at `outputs/dedup_registry.json`.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `Connection refused` to Ollama | Container not ready | `docker compose ps` — wait for healthy state |
| Obscura pages time out | Obscura crashed or blocked | `docker compose logs obscura` |
| Enrichment returns no contacts | Missing API keys | Check `APOLLO_API_KEY` and `HUNTER_API_KEY` in `.env` |
| `LLM provider requires an api_key` | `LLM_PROVIDER=openai` without key | Add `LLM_API_KEY` to `.env` |
| OpenAI returns 401 | Invalid or expired key | Rotate key in `.env` and restart services |
| Groq/Together returns 404 | Wrong base URL | Ensure `LLM_BASE_URL` ends with `/v1` |
| Run folder already exists | Duplicate `run_id` | Change `run_id` in input JSON or `rm -rf outputs/run_xxx/` |
| Few leads after filtering | Too many drops | Inspect `outputs/{run_id}/dropped_records.jsonl` for reasons |
| Empty `leads.csv` | All records dropped | Check `summary.json` pipeline counts to find the bottleneck |
| Scraping returns nothing | LLM not responding | Verify Ollama is running or external LLM key is valid |

### Check pipeline health quickly

```bash
# Are all containers up?
docker compose ps

# Any errors in the last 50 lines?
docker compose logs --tail=50

# How many records at each stage?
for f in outputs/run_mock_test/*.jsonl; do
  echo "$(basename $f): $(wc -l < $f) lines"
done
```
