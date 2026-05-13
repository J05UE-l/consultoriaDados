# Prospecting Bot — Service 03

> Enrichment Service  
> Architecture: Sequential Pipeline · Language: Python · Runtime: Docker

---

## Table of Contents

1. [Overview](#overview)
2. [Responsibilities](#responsibilities)
3. [Project Structure](#project-structure)
4. [Internal Logic](#internal-logic)
   - [Reading Input](#reading-input)
   - [Record Iteration](#record-iteration)
   - [Job Dispatch](#job-dispatch)
   - [Result Merging](#result-merging)
   - [Confidence Score Update](#confidence-score-update)
   - [Hard Disqualifier Check](#hard-disqualifier-check)
   - [Writing Output](#writing-output)
   - [Pipeline Trigger](#pipeline-trigger)
5. [Enrichment Jobs](#enrichment-jobs)
   - [Job 1 — Contact Resolution](#job-1--contact-resolution)
   - [Job 2 — Tech Stack Detection](#job-2--tech-stack-detection)
   - [Job 3 — CNPJ Verification](#job-3--cnpj-verification)
   - [Job 4 — Job Posting Scan](#job-4--job-posting-scan)
6. [Scoring Impact](#scoring-impact)
7. [Enriched Record Schema](#enriched-record-schema)
8. [Output](#output)
9. [Error Handling](#error-handling)
10. [Environment Variables](#environment-variables)

---

## Overview

Service 03 receives raw normalized records from Service 02 and enriches each one with four targeted jobs: contact resolution, tech stack detection, CNPJ verification, and job posting analysis. Its goal is to maximize the information density of each record before it reaches the scoring service. It does not make final pass/fail decisions — it fills gaps and surfaces evidence.

---

## Responsibilities

- Read all records from `raw_records.jsonl`
- Run four enrichment jobs concurrently per record
- Merge job results into the record
- Adjust the confidence score based on enrichment findings
- Drop records that return hard disqualifiers during enrichment
- Write enriched records to `enriched_records.jsonl`
- Trigger Service 04 on completion

---

## Project Structure

```
enrichment-service/
├── main.py                      # Entry point
├── reader.py                    # Reads raw_records.jsonl line by line
├── merger.py                    # Merges all job results into the record
├── scorer_update.py             # Adjusts confidence score post-enrichment
├── disqualifier.py              # Checks for hard disqualifiers post-enrichment
├── writer.py                    # Writes to enriched_records.jsonl
├── trigger.py                   # HTTP POST to filtering service
├── jobs/
│   ├── base.py                  # Abstract job interface
│   ├── contact_resolution.py    # Job 1
│   ├── tech_stack.py            # Job 2
│   ├── cnpj.py                  # Job 3
│   └── job_postings.py          # Job 4
└── clients/
    ├── apollo.py
    ├── hunter.py
    ├── wappalyzer.py
    ├── receita_federal.py
    └── gupy.py
```

---

## Internal Logic

### Reading Input

The service reads `outputs/{run_id}/raw_records.jsonl` line by line. Each line is a complete JSON object representing one normalized record. Records are processed one at a time in sequence — the service does not load the entire file into memory.

---

### Record Iteration

For each record read from the file, the service runs the full enrichment pipeline: four jobs, a merge, a score update, a disqualifier check, and a write. Only then does it move to the next record. This sequential-per-record approach means the output file is written progressively — if the service is interrupted mid-run, all records up to that point are already on disk.

---

### Job Dispatch

For each record, all four enrichment jobs are dispatched concurrently using `asyncio.gather`. Each job receives the full record and the run config, and returns a partial result object containing only the fields that job is responsible for. Jobs do not share state with each other and do not depend on each other's results.

Each job has an individual timeout defined in the environment config. If a job exceeds its timeout, it returns an empty result with a failure flag — it does not block the other three jobs or kill the record.

---

### Result Merging

After all four jobs complete (or timeout), their results are merged into the original record by `merger.py`. The merge is additive — job results fill in null fields from the scraping stage. Existing non-null fields from scraping are never overwritten by enrichment. If two jobs return conflicting data for the same field (which should not happen given the job separation, but is handled defensively), the scraping-stage value takes precedence.

---

### Confidence Score Update

After merging, `scorer_update.py` adjusts the `confidence_score` inherited from the scraping stage. Adjustments are based on what each job found — positive findings increase the score, negative findings decrease it, and hard disqualifiers are flagged for immediate dropping. The adjustments are additive and the score is capped at `1.0`. The full adjustment logic is described in the [Scoring Impact](#scoring-impact) section.

---

### Hard Disqualifier Check

After the score update, `disqualifier.py` checks three conditions that warrant immediate dropping regardless of score:

- `tech_stack.data_infrastructure_present` is `true` — the company already has what we sell
- `job_postings.data_engineering_hiring` is `true` — they are actively hiring someone to build it in-house
- `cnpj_verification.status` is not `ATIVA` — the company is legally suspended or closed

Records that fail any of these checks are written to `dropped_records.jsonl` with the disqualifier reason and are not forwarded to Service 04.

---

### Writing Output

Records that pass the disqualifier check are written to `enriched_records.jsonl` in the same newline-delimited format as the input. The full enriched record — including all job outputs merged in — is written as a single JSON object per line.

---

### Pipeline Trigger

Once all records have been processed, the service sends an HTTP POST to Service 04 with the `run_id`. Service 04 reads `enriched_records.jsonl` and begins filtering and scoring.

---

## Enrichment Jobs

### Job 1 — Contact Resolution

**Goal:** Find the CTO or equivalent technical decision-maker at the company.

**Sources and priority order:**

1. Apollo.io — queried with company domain and target roles from `config.scraping.contact_roles`. Returns name, role, email, and LinkedIn URL if available.
2. Hunter.io — queried with company domain to find email addresses. Used as a fallback if Apollo returns a contact without an email.
3. LinkedIn scraping via Playwright → Obscura — used if Apollo returns no result. The service navigates to the company's LinkedIn page, opens the people tab, and filters by the target roles.

**Selection logic:** Among all contacts returned from any source, the one with the highest role seniority is selected. If multiple contacts share the same seniority level, the one with a verified email is preferred. The seniority order is: CTO → VP of Engineering → Head of Engineering → Co-founder (technical) → Tech Lead.

**Failure behavior:** If no contact matching any of the target roles is found across all sources, the contact fields remain null and a warning is added to the record. The record is not dropped — the company data alone may be actionable.

---

### Job 2 — Tech Stack Detection

**Goal:** Determine what software tools the company is running, specifically to detect the presence or absence of data infrastructure.

**Sources:**

1. Wappalyzer — runs against the company's domain via Playwright. Detects frontend frameworks, analytics tools, CRM platforms, and cloud providers from JavaScript signatures.
2. BuiltWith API — queried with the company domain. Returns a broader set of detected technologies including backend and infrastructure tools.

**Negative stack signals — automatic disqualifier:**

If any of the following are detected, `data_infrastructure_present` is set to `true` and the record is flagged for dropping after merge:

```
Snowflake, Databricks, dbt, Apache Airflow, Fivetran,
Stitch, Matillion, Apache Spark, Prefect, Dagster, Meltano
```

**Positive stack signals — score boost:**

```
Metabase, Power BI, Looker, Google Sheets API, Retool,
Zapier, Make, AWS (any service), Google Cloud, Azure
```

These indicate data awareness without data engineering maturity — the ideal buyer state.

**Failure behavior:** If both Wappalyzer and BuiltWith fail, the tech stack fields remain null. The record is not dropped — absence of evidence is not evidence of existing infrastructure.

---

### Job 3 — CNPJ Verification

**Goal:** Verify the company's founding date and legal operational status against the Brazilian Receita Federal registry.

**Source:** Brasil API (`brasilapi.com.br/api/cnpj/v1/{cnpj}`) — a free public wrapper around the Receita Federal database.

**Lookup strategy:** The service searches for the CNPJ using the company name and domain. Once the CNPJ number is found, it queries the registry for the full record and extracts:

- `abertura` — the legal opening date, used as the verified founding date
- `situacao` — legal status (`ATIVA`, `BAIXADA`, `SUSPENSA`, etc.)
- `porte` — company size classification (`ME`, `EPP`, `DEMAIS`)
- `razao_social` — registered legal name

The `abertura` year is compared against `founded_year_min` and `founded_year_max` from the config. If it falls outside this window, the record is flagged for dropping.

`situacao` must equal `ATIVA`. Any other status (suspended, closed, inactive) triggers a drop.

**Failure behavior:** If the CNPJ cannot be found, a warning is added and `cnpj_verification.verified` is set to `false`. The record is not dropped — some companies operate under holding structures or have not yet registered a public CNPJ.

---

### Job 4 — Job Posting Scan

**Goal:** Detect whether the company is actively hiring for data engineering roles (disqualifier) or data-adjacent roles (positive signal).

**Sources:**

1. LinkedIn Jobs — searched by company name for active postings
2. Gupy — a Brazilian job board widely used by mid-market companies
3. Company website `/careers` or `/vagas` page — scraped via Playwright as a fallback

**Classification logic:** Each open role title is classified into one of four categories:

- `DATA_ENGINEERING` — Data Engineer, Analytics Engineer, Data Platform Engineer
- `DATA_ADJACENT` — Data Analyst, BI Analyst, Cientista de Dados
- `ENGINEERING` — Backend, Software Engineer, DevOps, SRE
- `OTHER` — everything else

If one or more `DATA_ENGINEERING` roles are found, `data_engineering_hiring` is set to `true` and the record is flagged for dropping. The company is actively solving the problem we would sell to them.

**Failure behavior:** If all sources fail to return results, the job posting fields remain null. The record is not dropped.

---

## Scoring Impact

After all four jobs complete and are merged, the confidence score is adjusted as follows. Adjustments are additive and the total is capped at `1.0`.

| Job | Condition | Adjustment |
|---|---|---|
| Contact | CTO or VP Eng found with verified email | +0.08 |
| Contact | CTO or VP Eng found, no email | +0.04 |
| Contact | No target role found | 0 |
| Tech stack | Positive signals, no negative signals | +0.10 |
| Tech stack | No signals either way | 0 |
| Tech stack | Negative signals found | → DROP |
| CNPJ | Verified ATIVA, founding year in window | +0.07 |
| CNPJ | Not found | 0 (warning added) |
| CNPJ | Inactive or year out of window | → DROP |
| Job postings | Data-adjacent roles, no data engineering | +0.10 |
| Job postings | No data roles at all | +0.05 |
| Job postings | Data engineering roles found | → DROP |

---

## Enriched Record Schema

```json
{
  "run_id": "run_001",
  "source": "crunchbase",
  "scraped_at": "2026-05-12T10:22:00Z",
  "enriched_at": "2026-05-12T10:24:15Z",
  "enriched": true,
  "confidence_score": 0.91,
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
    "hq_city": "São Paulo"
  },
  "contact": {
    "name": "Rafael Souza",
    "role": "CTO",
    "linkedin_url": "linkedin.com/in/rafaelsouza",
    "email": "rafael@converta.ai",
    "email_confidence": 0.91,
    "source": "apollo"
  },
  "tech_stack": {
    "detected": ["AWS", "Metabase", "Zapier", "HubSpot"],
    "negative_signals_found": [],
    "positive_signals_found": ["AWS", "Metabase"],
    "data_infrastructure_present": false,
    "source": "wappalyzer+builtwith"
  },
  "cnpj_verification": {
    "cnpj": "12.345.678/0001-99",
    "registered_name": "CONVERTA AI LTDA",
    "opening_date": "2019-03-15",
    "opening_year": 2019,
    "status": "ATIVA",
    "porte": "DEMAIS",
    "verified": true,
    "founding_year_match": true,
    "source": "receita_federal"
  },
  "job_postings": {
    "total_open_roles": 5,
    "data_engineering_roles": 0,
    "data_adjacent_roles": 1,
    "engineering_roles": 3,
    "data_engineering_hiring": false,
    "sample_postings": ["Analista de Dados Júnior", "Backend Engineer"],
    "source": "linkedin_jobs+gupy"
  }
}
```

---

## Output

```
outputs/
└── run_001/
    ├── run_config.json
    ├── raw_records.jsonl
    ├── dropped_records.jsonl    ← updated with enrichment-stage drops
    └── enriched_records.jsonl  ← one enriched record per line
```

---

## Error Handling

| Failure | Behavior |
|---|---|
| Job exceeds timeout | Job returns empty result, warning added, other jobs unaffected |
| Apollo rate limited | Falls through to Hunter, then LinkedIn scraping |
| Wappalyzer fails | BuiltWith tried as fallback |
| CNPJ API unavailable | `cnpj_verification.verified: false`, warning added |
| All job posting sources fail | Fields remain null, record not dropped |
| Hard disqualifier found | Record written to `dropped_records.jsonl`, not forwarded |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OUTPUT_BASE_PATH` | `./outputs` | Root folder for run output |
| `APOLLO_API_KEY` | — | Apollo.io API key |
| `HUNTER_API_KEY` | — | Hunter.io API key |
| `BUILTWITH_API_KEY` | — | BuiltWith API key |
| `OBSCURA_HOST` | `obscura` | Shared Obscura container |
| `OBSCURA_PORT` | `9222` | CDP port |
| `OLLAMA_HOST` | `ollama` | Shared Ollama container |
| `OLLAMA_MODEL` | `qwen2.5:14b` | Model for classification tasks |
| `JOB_TIMEOUT_SECONDS` | `15` | Max time per enrichment job |
| `FILTERING_SERVICE_URL` | `http://filtering-service:8003` | Service 04 trigger URL |
| `LOG_LEVEL` | `INFO` | Python logging level |

---

*Last updated: May 2026 · Service 03 — Enrichment*
