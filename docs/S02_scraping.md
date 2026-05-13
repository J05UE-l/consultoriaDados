# Prospecting Bot — Service 02

> Scraping Service  
> Architecture: Sequential Pipeline · Language: Python · Runtime: Docker

---

## Table of Contents

1. [Overview](#overview)
2. [Responsibilities](#responsibilities)
3. [Project Structure](#project-structure)
4. [Internal Logic](#internal-logic)
   - [Reading the Config](#reading-the-config)
   - [Agent Initialization](#agent-initialization)
   - [Adapter Dispatch](#adapter-dispatch)
   - [Adapter Logic](#adapter-logic)
   - [Normalization](#normalization)
   - [Writing Output](#writing-output)
   - [Pipeline Trigger](#pipeline-trigger)
5. [Tools](#tools)
   - [Obscura](#obscura)
   - [Ollama Agent](#ollama-agent)
6. [Normalized Record Schema](#normalized-record-schema)
7. [Output](#output)
8. [Environment Variables](#environment-variables)

---

## Overview

Service 02 is responsible for discovering raw company records from the web. It receives the validated config from Service 01, instantiates an LLM agent that controls a headless browser, navigates configured sources, extracts company data, normalizes it to a common schema, and writes the results to disk for Service 03 to consume.

---

## Responsibilities

- Read the validated run config from `run_config.json`
- Build an LLM agent using the `llm_context` block
- Dispatch the agent across all configured sources
- Navigate each source using Playwright connected to Obscura
- Extract raw company records from each source
- Normalize all records to a common schema regardless of source
- Apply the `guardrails` checks defined in the config
- Write all passing records to `raw_records.jsonl`
- Trigger Service 03 on completion

---

## Project Structure

```
scraping-service/
├── main.py                  # Entry point — receives trigger, starts run
├── agent.py                 # LLM agent loop (Ollama)
├── browser.py               # Playwright session manager → Obscura CDP
├── normalizer.py            # Maps adapter output to common schema
├── guardrails.py            # Per-record guardrail enforcement
├── writer.py                # Appends normalized records to raw_records.jsonl
├── trigger.py               # HTTP POST to enrichment service
└── adapters/
    ├── base.py              # Abstract adapter interface
    ├── crunchbase.py
    ├── linkedin.py
    └── google.py
```

---

## Internal Logic

### Reading the Config

On trigger, the service reads `outputs/{run_id}/run_config.json` from disk. This file is the single source of truth for the run — the service reads `icp`, `llm_context`, `scraping`, and `guardrails` from it. It does not accept any parameters from the HTTP trigger body beyond the `run_id`.

---

### Agent Initialization

Before any browsing begins, the service constructs the LLM agent's system prompt from the `llm_context` block in the config. The prompt tells the agent:

- What it is looking for and why (the `objective`)
- What role it is playing (the `persona`)
- The target company profile — headcount range, founding year range, geography, target niches
- What signals to treat as positive and what signals to treat as disqualifying
- How to score each company it finds
- What fields it must extract and what fields are optional

The agent is given access to three browser tools: navigate to a URL, extract structured data from the current page, and execute a search query. The agent decides the sequence of tool calls autonomously — the service only provides the starting context and the target source.

---

### Adapter Dispatch

The service reads the `sources` list from the config and dispatches one adapter per source. All adapters run concurrently via `asyncio.gather` — LinkedIn, Crunchbase, and Google all run in parallel, each with its own browser page and its own agent context.

Each adapter is capped at `max_results_per_source` records. Once a source adapter reaches this cap, it stops browsing and returns whatever it has collected.

A per-adapter rate limiter is enforced in memory — each adapter tracks its own request count and inserts a delay when it approaches the configured threshold for that source. This is handled entirely within the adapter and is invisible to the agent.

---

### Adapter Logic

Each adapter follows the same two-phase structure defined in `base.py`:

**Phase 1 — Search**

The adapter constructs a search query from the config parameters (niche, geography, company size indicators) and executes it against the source. The result is a list of candidate URLs — company profile pages, search result pages, or directory listings depending on the source.

**Phase 2 — Extract**

For each candidate URL, the adapter navigates to the page and passes the rendered HTML to the agent. The agent reads the page content and extracts a raw company record: name, domain, founding date, headcount, description, location, LinkedIn URL, and any visible tags or signals. The agent also produces a confidence score based on how clearly the signals matched the target profile.

The agent decides whether to follow pagination, visit sub-pages (like a team page for headcount estimation), or move on to the next candidate. This reasoning happens inside the agent loop and is not scripted at the adapter level.

---

### Normalization

After each adapter returns its raw records, the normalizer maps every record to the common schema regardless of which source produced it. Fields that are not available from a given source are set explicitly to `null` — never omitted. This ensures every downstream service receives the same shape regardless of source.

The normalizer also records the source name and the timestamp of extraction on every record.

---

### Guardrail Enforcement

Before a record is written to disk, the guardrails from the config are applied:

- Records missing any field listed in `reject_if_missing` are dropped and logged with the reason
- Records missing fields in `flag_if_missing` are passed through with a `warnings` array entry
- Records where `confidence_score` is below `min_confidence_score` are dropped
- If `require_verifiable_founding_date` is true, records whose `founded_year` does not come from one of the `founding_date_accepted_sources` are dropped
- If `require_linkedin_presence` is true, records with no `linkedin_url` are dropped

Dropped records are written to a separate `dropped_records.jsonl` with the drop reason attached. They are never forwarded to Service 03 but are preserved for inspection.

---

### Writing Output

Passing records are written to `raw_records.jsonl` one line at a time as they come in from each adapter. The file uses newline-delimited JSON — one complete JSON object per line. This format is streamable and can be inspected mid-run by opening the file in any text editor.

---

### Pipeline Trigger

Once all adapters have completed and all records have been written, the service sends an HTTP POST to Service 03 with the `run_id`. Service 03 then reads `raw_records.jsonl` from disk and begins enrichment.

---

## Tools

### Obscura

Obscura is a Rust-based headless browser engine that runs as a separate Docker container. It exposes the Chrome DevTools Protocol on port `9222`. Playwright connects to it exactly as it would connect to headless Chrome — no adapter-level changes needed.

Obscura is started with stealth mode enabled, which handles fingerprint randomization, `navigator.webdriver` spoofing, and tracker blocking across all sessions. This replaces the need for any external anti-bot proxy service.

All browser sessions across all adapters connect to the same Obscura instance. Each adapter gets its own browser page within that instance.

### Ollama Agent

Ollama runs locally as a separate Docker container and serves the chosen LLM model via a REST API. The agent loop in `agent.py` calls this API repeatedly — passing the current page content and the system prompt — and receives a structured extraction or a tool call in return.

The agent loop runs until the adapter either reaches `max_results_per_source` or the agent declares the source exhausted. The LLM never directly touches the browser — it only reads content and returns instructions. The adapter executes those instructions via Playwright.

---

## Normalized Record Schema

```json
{
  "run_id": "run_001",
  "source": "crunchbase",
  "scraped_at": "2026-05-12T10:22:00Z",
  "confidence_score": 0.82,
  "warnings": [],
  "company": {
    "name": "Converta AI",
    "domain": "converta.ai",
    "location": "São Paulo, Brazil",
    "founded_year": 2019,
    "founded_year_source": "crunchbase",
    "headcount_range": "11-50",
    "niche": "fintech",
    "description": "AI-powered sales automation for SMBs.",
    "linkedin_url": "linkedin.com/company/converta-ai",
    "funding_stage": "Seed",
    "hq_city": "São Paulo",
    "tech_stack_signals": [],
    "recent_job_postings": []
  },
  "contact": {
    "name": null,
    "role": null,
    "linkedin_url": null,
    "email": null
  }
}
```

---

## Output

```
outputs/
└── run_001/
    ├── run_config.json          ← written by Service 01
    ├── raw_records.jsonl        ← one record per line, passing guardrails
    └── dropped_records.jsonl   ← dropped records with drop reason
```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OUTPUT_BASE_PATH` | `./outputs` | Root folder for run output |
| `OBSCURA_HOST` | `obscura` | Obscura container hostname |
| `OBSCURA_PORT` | `9222` | CDP WebSocket port |
| `OLLAMA_HOST` | `ollama` | Ollama container hostname |
| `OLLAMA_PORT` | `11434` | Ollama API port |
| `OLLAMA_MODEL` | `qwen2.5:14b` | LLM model for the agent |
| `ENRICHMENT_SERVICE_URL` | `http://enrichment-service:8002` | Service 03 trigger URL |
| `MAX_CONCURRENCY` | `5` | Max parallel Playwright pages |
| `REQUEST_DELAY_MS` | `1500` | Delay between requests per adapter |
| `LOG_LEVEL` | `INFO` | Python logging level |

---

*Last updated: May 2026 · Service 02 — Scraping*
