# Prospecting Bot — Project Overview

> Automated B2B Lead Prospecting Pipeline  
> Architecture: Sequential Microservices · Language: Python · Runtime: Docker

---

## Table of Contents

1. [What This Project Does](#what-this-project-does)
2. [Project Structure](#project-structure)
3. [Pipeline Overview](#pipeline-overview)
4. [File Flow](#file-flow)
5. [Tech Stack](#tech-stack)
6. [Docker Setup](#docker-setup)
7. [Running the Project](#running-the-project)
8. [Reading Results](#reading-results)
9. [Debugging](#debugging)
10. [Service Documentation Index](#service-documentation-index)

---

## What This Project Does

This bot automates the discovery and qualification of B2B prospects from the web. Given a set of parameters — target industry, company size, years of operation, geography — it scrapes multiple sources, enriches each result with contact data and verification, scores every lead against a weighted model, removes duplicates across runs, and outputs a ready-to-use spreadsheet.

**Target use case:** Finding mid-sized Brazilian companies (40–100 employees, 3–6 years in operation) in crisis-resistant niches that lack data infrastructure — the ideal buyer for a data pipeline automation service.

**What you get at the end of each run:**

- `leads.csv` — every qualified lead ranked by score, open in Excel or Google Sheets
- `contacts.csv` — outreach-ready contact list with names, roles, and emails
- `summary.json` — full run statistics, tier distribution, and top leads

---

## Project Structure

```
prospecting-bot/
│
├── docker-compose.yml               # Wires all containers together
├── .env                             # API keys and environment config
├── .env.example                     # Template for .env
│
├── inputs/
│   └── run_config_template.json     # Input JSON template for a new run
│
├── outputs/                         # All run output lives here (gitignored)
│   ├── dedup_registry.json          # Cross-run deduplication memory
│   └── run_001/                     # One folder per run
│       ├── run_config.json
│       ├── raw_records.jsonl
│       ├── enriched_records.jsonl
│       ├── scored_records.jsonl
│       ├── deduped_records.jsonl
│       ├── dropped_records.jsonl
│       ├── leads.csv
│       ├── contacts.csv
│       └── summary.json
│
├── docs/                            # Service documentation
│   ├── project_overall.md           ← you are here
│   ├── S01_configuration.md
│   ├── S02_scraping.md
│   ├── S03_enrichment.md
│   ├── S04_filtering_scoring.md
│   ├── S05_deduplication.md
│   ├── S06_storage.md
│   └── S07_reporting.md
│
├── config-service/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py
│   ├── models/
│   │   ├── config.py
│   │   └── validators.py
│   ├── deriver.py
│   ├── initializer.py
│   └── trigger.py
│
├── scraping-service/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py
│   ├── agent.py
│   ├── browser.py
│   ├── normalizer.py
│   ├── guardrails.py
│   ├── writer.py
│   ├── trigger.py
│   └── adapters/
│       ├── base.py
│       ├── crunchbase.py
│       ├── linkedin.py
│       └── google.py
│
├── enrichment-service/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py
│   ├── reader.py
│   ├── merger.py
│   ├── scorer_update.py
│   ├── disqualifier.py
│   ├── writer.py
│   ├── trigger.py
│   ├── jobs/
│   │   ├── base.py
│   │   ├── contact_resolution.py
│   │   ├── tech_stack.py
│   │   ├── cnpj.py
│   │   └── job_postings.py
│   └── clients/
│       ├── apollo.py
│       ├── hunter.py
│       ├── wappalyzer.py
│       ├── receita_federal.py
│       └── gupy.py
│
├── filtering-service/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py
│   ├── reader.py
│   ├── hard_filter.py
│   ├── tier_classifier.py
│   ├── evidence.py
│   ├── writer.py
│   ├── trigger.py
│   └── scoring/
│       ├── engine.py
│       ├── niche_fit.py
│       ├── data_infrastructure.py
│       ├── size_fit.py
│       └── seniority.py
│
├── dedup-service/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py
│   ├── reader.py
│   ├── registry.py
│   ├── normalizer.py
│   ├── freshness.py
│   ├── delta.py
│   ├── writer.py
│   └── trigger.py
│
├── storage-service/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py
│   ├── reader.py
│   ├── flattener.py
│   ├── leads_writer.py
│   ├── contacts_writer.py
│   ├── summarizer.py
│   └── trigger.py
│
├── reporting-service/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── main.py
│
├── obscura/
│   └── Dockerfile               # Downloads Obscura binary, exposes CDP on 9222
│
└── ollama/
    └── Dockerfile               # Pulls and serves the LLM model
```

---

## Pipeline Overview

The pipeline is sequential — each service completes fully before triggering the next. There are no concurrent consumers, no message queues, and no shared databases. Services communicate via HTTP triggers and share data through files written to the run output folder.

```
Caller
  │
  │ POST /config/run  (input JSON)
  ▼
┌─────────────────────┐
│ 01 Configuration    │  Validates input, derives fields, writes run_config.json
└──────────┬──────────┘
           │ POST /scrape/run
           ▼
┌─────────────────────┐
│ 02 Scraping         │  LLM agent + Playwright → Obscura, writes raw_records.jsonl
└──────────┬──────────┘
           │ POST /enrich/run
           ▼
┌─────────────────────┐
│ 03 Enrichment       │  Contact, tech stack, CNPJ, job posting jobs
└──────────┬──────────┘  writes enriched_records.jsonl
           │ POST /filter/run
           ▼
┌─────────────────────┐
│ 04 Filtering        │  Hard filters + 4-dimension scoring + tier classification
└──────────┬──────────┘  writes scored_records.jsonl
           │ POST /dedup/run
           ▼
┌─────────────────────┐
│ 05 Deduplication    │  Cross-run registry check, freshness window, score delta
└──────────┬──────────┘  writes deduped_records.jsonl, updates dedup_registry.json
           │ POST /store/run
           ▼
┌─────────────────────┐
│ 06 Storage          │  Flattens records, writes leads.csv, contacts.csv, summary.json
└──────────┬──────────┘
           │ POST /report/run
           ▼
┌─────────────────────┐
│ 07 Reporting        │  Reads summary.json, generates human-facing report
└─────────────────────┘
```

---

## File Flow

Every file produced by the pipeline lives inside the run's output folder. Each file is the complete output of one service and the complete input of the next. Every intermediate file is human-readable and can be inspected at any point.

```
outputs/run_001/

run_config.json          ← written by 01, read by all downstream services
        │
raw_records.jsonl        ← written by 02, read by 03
        │
enriched_records.jsonl   ← written by 03, read by 04
        │
scored_records.jsonl     ← written by 04, read by 05
        │
deduped_records.jsonl    ← written by 05, read by 06
        │
leads.csv                ← written by 06 ← primary deliverable
contacts.csv             ← written by 06 ← outreach list
summary.json             ← written by 06, read by 07

dropped_records.jsonl    ← appended by 02, 03, 04, 05 throughout the run
```

`dedup_registry.json` lives at the root of `outputs/` and is the only file that persists across runs.

---

## Tech Stack

| Layer | Tool | Why |
|---|---|---|
| Language | Python 3.12 | Ecosystem fit — Playwright, async, data tooling |
| Browser engine | Obscura | 30 MB vs 200 MB Chrome, built-in stealth, instant startup |
| Browser control | Playwright (async) | CDP connection to Obscura, same API as headless Chrome |
| LLM agent | Ollama + qwen2.5:14b | Fully local, no API cost, strong tool-use reasoning |
| Inter-service | HTTP (FastAPI) | Simple, debuggable, no broker needed |
| Data passing | JSONL files | Human-readable, streamable, inspectable mid-run |
| Final output | CSV + JSON | Opens in any spreadsheet, no database needed |
| Deduplication | JSON file on disk | O(1) dict lookup, zero infrastructure |
| Containerization | Docker + Compose | Isolates services, reproducible environment |

### Why not Redis or PostgreSQL

Redis was originally planned as the message queue between services and as the deduplication store. PostgreSQL was planned as the storage layer. Both were dropped because:

- The pipeline runs locally for a single user — there is no concurrency problem to solve
- Sequential file passing is simpler to debug — every intermediate state is visible on disk
- A JSON file is a perfectly adequate deduplication registry at this scale
- CSV output is more immediately useful than a database for the actual use case (opening leads in a spreadsheet)

---

## Docker Setup

All services run as Docker containers on a shared internal network. Obscura and Ollama are infrastructure containers shared by multiple services — they are not restarted between pipeline stages.

```yaml
# docker-compose.yml (abbreviated)

services:

  config-service:
    build: ./config-service
    ports: ["8000:8000"]
    volumes: ["./outputs:/app/outputs", "./inputs:/app/inputs"]
    environment:
      - SCRAPING_SERVICE_URL=http://scraping-service:8001

  scraping-service:
    build: ./scraping-service
    ports: ["8001:8001"]
    volumes: ["./outputs:/app/outputs"]
    environment:
      - OBSCURA_HOST=obscura
      - OLLAMA_HOST=ollama
      - ENRICHMENT_SERVICE_URL=http://enrichment-service:8002
    depends_on: [obscura, ollama]

  enrichment-service:
    build: ./enrichment-service
    ports: ["8002:8002"]
    volumes: ["./outputs:/app/outputs"]
    environment:
      - OBSCURA_HOST=obscura
      - OLLAMA_HOST=ollama
      - APOLLO_API_KEY=${APOLLO_API_KEY}
      - HUNTER_API_KEY=${HUNTER_API_KEY}
      - BUILTWITH_API_KEY=${BUILTWITH_API_KEY}
      - FILTERING_SERVICE_URL=http://filtering-service:8003
    depends_on: [obscura, ollama]

  filtering-service:
    build: ./filtering-service
    ports: ["8003:8003"]
    volumes: ["./outputs:/app/outputs"]
    environment:
      - OLLAMA_HOST=ollama
      - DEDUP_SERVICE_URL=http://dedup-service:8004
    depends_on: [ollama]

  dedup-service:
    build: ./dedup-service
    ports: ["8004:8004"]
    volumes: ["./outputs:/app/outputs"]
    environment:
      - STORAGE_SERVICE_URL=http://storage-service:8005

  storage-service:
    build: ./storage-service
    ports: ["8005:8005"]
    volumes: ["./outputs:/app/outputs"]
    environment:
      - REPORTING_SERVICE_URL=http://reporting-service:8006

  reporting-service:
    build: ./reporting-service
    ports: ["8006:8006"]
    volumes: ["./outputs:/app/outputs"]

  obscura:
    build: ./obscura
    ports: ["9222:9222"]
    command: ["obscura", "serve", "--port", "9222", "--stealth"]

  ollama:
    image: ollama/ollama:latest
    ports: ["11434:11434"]
    volumes: ["ollama_data:/root/.ollama"]

volumes:
  ollama_data:
```

The `./outputs` folder is mounted into every service container at `/app/outputs`. All services read and write to the same physical folder on the host machine — this is how file passing works across containers without a shared database.

---

## Running the Project

### 1. Prerequisites

- Docker 27+ and Docker Compose v2
- ~10 GB free disk space (for the Ollama model)
- API keys for Apollo.io, Hunter.io, and BuiltWith

### 2. Configure environment

```
cp .env.example .env
# fill in APOLLO_API_KEY, HUNTER_API_KEY, BUILTWITH_API_KEY
```

### 3. Start all containers

```
docker compose up --build
```

### 4. Pull the LLM model (first run only)

```
docker compose exec ollama ollama pull qwen2.5:14b
```

### 5. Prepare your input file

Copy `inputs/run_config_template.json`, set a unique `run_id`, fill in your parameters, and save it.

### 6. Trigger a run

```
curl -X POST http://localhost:8000/config/run \
  -H "Content-Type: application/json" \
  -d @inputs/my_run.json
```

The pipeline runs automatically from this point. Service 01 validates the input and triggers each subsequent service in sequence.

### 7. Monitor progress

Each service logs its progress to stdout. View all service logs together:

```
docker compose logs -f
```

View a single service:

```
docker compose logs -f scraping-service
```

### 8. Check intermediate files

At any point during a run, inspect the intermediate files in the run folder:

```
outputs/run_001/raw_records.jsonl       # after scraping completes
outputs/run_001/enriched_records.jsonl  # after enrichment completes
outputs/run_001/dropped_records.jsonl   # accumulates throughout
```

---

## Reading Results

When the run completes, open the output folder for the run:

```
outputs/run_001/
├── leads.csv       ← open this first
├── contacts.csv    ← use this for outreach
└── summary.json    ← run statistics
```

`leads.csv` is sorted by `final_score` descending. The first rows are your best leads. Filter by the `tier` column (`HOT` / `WARM` / `COLD`) to narrow focus. The `score_direction` column flags companies that scored significantly higher than in a previous run — worth prioritizing.

`contacts.csv` is also sorted by score. If you import it into an outreach tool, sort or filter by `tier` to sequence your outreach.

---

## Debugging

| Symptom | Where to look |
|---|---|
| Run never starts | Service 01 logs — validation likely failed |
| Few records after scraping | `raw_records.jsonl` — check `dropped_records.jsonl` for guardrail failures |
| Many enrichment drops | `dropped_records.jsonl` — filter by `enrichment_stage` drop reasons |
| All leads scoring low | `scored_records.jsonl` — check dimension scores to see which dimension is dragging |
| Unexpected duplicates | `dedup_registry.json` — inspect last_seen_at for affected domains |
| Empty leads.csv | `summary.json` — check `pipeline_counts` to see where records were lost |
| Scraping returns nothing | Obscura or Ollama logs — browser or LLM may have failed to start correctly |

---

## Service Documentation Index

Each service has its own full documentation covering responsibilities, internal logic, file schemas, and configuration.

| Service | File | Description |
|---|---|---|
| 01 Configuration | `S01_configuration.md` | Input validation, field derivation, run initialization |
| 02 Scraping | `S02_scraping.md` | LLM agent, Playwright → Obscura, adapters, normalization |
| 03 Enrichment | `S03_enrichment.md` | Contact resolution, tech stack, CNPJ, job posting jobs |
| 04 Filtering & Scoring | `S04_filtering_scoring.md` | Hard filters, 4-dimension scoring model, tier classification |
| 05 Deduplication | `S05_deduplication.md` | Cross-run registry, freshness window, score delta |
| 06 Storage | `S06_storage.md` | CSV output, summary generation |
| 07 Reporting | `S07_reporting.md` | Human-facing run report |

---

*Last updated: May 2026 · Prospecting Bot*
