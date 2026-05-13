# Prospecting Bot — Service 06

> Storage Service  
> Architecture: Sequential Pipeline · Language: Python · Runtime: Docker

---

## Table of Contents

1. [Overview](#overview)
2. [Responsibilities](#responsibilities)
3. [Project Structure](#project-structure)
4. [Internal Logic](#internal-logic)
   - [Reading Input](#reading-input)
   - [Flattening Records](#flattening-records)
   - [Writing leads.csv](#writing-leadscsv)
   - [Writing contacts.csv](#writing-contactscsv)
   - [Building summary.json](#building-summaryjson)
   - [Pipeline Trigger](#pipeline-trigger)
5. [Output File Schemas](#output-file-schemas)
   - [leads.csv](#leadscsv)
   - [contacts.csv](#contactscsv)
   - [summary.json](#summaryjson)
6. [Output](#output)
7. [Error Handling](#error-handling)
8. [Environment Variables](#environment-variables)

---

## Overview

Service 06 is the final transformation step of the pipeline. It reads fully processed records from `deduped_records.jsonl`, flattens the nested JSON structure, and produces three human-readable output files: a leads spreadsheet, a contacts spreadsheet, and a run summary. These files are the primary deliverable of the entire pipeline — the output a human opens to begin prospecting.

---

## Responsibilities

- Read all records from `deduped_records.jsonl`
- Flatten each nested record into a flat row structure suitable for a spreadsheet
- Write all lead rows to `leads.csv`
- Write all contact rows to `contacts.csv`
- Compute run-level statistics and write them to `summary.json`
- Trigger Service 07 on completion

---

## Project Structure

```
storage-service/
├── main.py              # Entry point
├── reader.py            # Reads deduped_records.jsonl
├── flattener.py         # Flattens nested record to row dict
├── leads_writer.py      # Writes leads.csv
├── contacts_writer.py   # Writes contacts.csv
├── summarizer.py        # Computes and writes summary.json
└── trigger.py           # HTTP POST to reporting service
```

---

## Internal Logic

### Reading Input

The service reads `outputs/{run_id}/deduped_records.jsonl` line by line and accumulates all records into memory before writing. Unlike upstream services that process records one at a time to minimize memory use, this service needs all records in memory simultaneously to compute aggregate statistics for `summary.json` and to write both CSV files with consistent ordering.

For the volumes expected in a local prospecting run (hundreds of records, not millions), this is not a concern.

---

### Flattening Records

Each record arriving from the deduplication service is a deeply nested JSON object — company fields, contact fields, tech stack fields, CNPJ fields, job posting fields, scoring fields, and dedup fields are all separate nested objects.

A spreadsheet row is flat. The flattener maps every nested field to a column name using dot-notation-style naming, making each row fully self-contained. Nested arrays (like `tech_stack.detected` or `job_postings.sample_postings`) are serialized as semicolon-separated strings within the cell.

The flattening is the same for both `leads.csv` and `contacts.csv`, except that `contacts.csv` takes only the contact-related columns and links back to the company via the domain column.

---

### Writing leads.csv

All flattened lead rows are written to `leads.csv` in a single pass. Rows are sorted by `final_score` descending before writing, so the highest-scoring leads appear at the top of the file when opened in a spreadsheet application.

The CSV is written with a header row derived from the column names of the first flattened record. All rows use UTF-8 encoding to correctly handle Portuguese characters in company names, locations, and descriptions.

---

### Writing contacts.csv

The contacts file is a separate, narrower view focused exclusively on the contact information needed for outreach. It contains fewer columns than `leads.csv` and is intended to be imported directly into an outreach tool or CRM.

Rows in `contacts.csv` are also sorted by `final_score` descending so outreach priority is immediately visible.

---

### Building summary.json

After all records are processed, the summarizer computes run-level statistics across the full set of records and writes them to `summary.json`. This file is what Service 07 reads to generate the human-facing report.

Statistics computed:

- Total records at each pipeline stage (scraped, enriched, scored, deduped, stored)
- Drop counts and reasons at each stage (read from `dropped_records.jsonl`)
- Tier distribution (HOT / WARM / COLD counts and percentages)
- New vs revisited lead counts
- Score distribution (min, max, mean, median across all stored leads)
- Top 10 leads by score with key fields
- Breakdown of leads by niche
- Breakdown of leads by city
- Count of leads with verified emails
- Count of leads with CNPJ verified
- Leads flagged as `score_improved` since last run

---

### Pipeline Trigger

Once all three files are written, the service sends an HTTP POST to Service 07 with the `run_id`.

---

## Output File Schemas

### leads.csv

Each row is one lead. Columns are sorted by importance — identity fields first, then company profile, then enrichment, then scoring.

| Column | Source field | Description |
|---|---|---|
| `domain` | `company.domain` | Normalized company domain |
| `company_name` | `company.name` | Company name |
| `tier` | `scoring.tier` | HOT / WARM / COLD |
| `final_score` | `scoring.final_score` | Composite score 0.0–1.0 |
| `niche` | `company.niche` | Detected industry |
| `hq_city` | `company.hq_city` | Headquarters city |
| `location` | `company.location` | Full location string |
| `headcount_range` | `company.headcount_range` | Headcount range string |
| `founded_year` | `company.founded_year` | Founding year |
| `founded_year_source` | `company.founded_year_source` | Source of founding year |
| `cnpj` | `cnpj_verification.cnpj` | CNPJ number |
| `cnpj_status` | `cnpj_verification.status` | ATIVA / null |
| `cnpj_verified` | `cnpj_verification.verified` | Boolean |
| `linkedin_url` | `company.linkedin_url` | Company LinkedIn page |
| `description` | `company.description` | Company description |
| `funding_stage` | `company.funding_stage` | Funding stage |
| `tech_stack_detected` | `tech_stack.detected` | Semicolon-separated list |
| `positive_signals` | `tech_stack.positive_signals_found` | Semicolon-separated list |
| `data_infrastructure_present` | `tech_stack.data_infrastructure_present` | Boolean |
| `data_engineering_hiring` | `job_postings.data_engineering_hiring` | Boolean |
| `data_adjacent_roles` | `job_postings.data_adjacent_roles` | Integer count |
| `total_open_roles` | `job_postings.total_open_roles` | Integer count |
| `niche_fit_score` | `scoring.dimensions.niche_fit.score` | 0.0–1.0 |
| `data_infra_score` | `scoring.dimensions.absence_of_data_infrastructure.score` | 0.0–1.0 |
| `size_fit_score` | `scoring.dimensions.size_fit.score` | 0.0–1.0 |
| `seniority_score` | `scoring.dimensions.seniority_of_contact.score` | 0.0–1.0 |
| `revisit` | `dedup.revisit` | Boolean — seen before |
| `score_direction` | `dedup.score_direction` | score_improved / score_declined / score_stable |
| `times_seen` | `dedup.times_seen` | Integer — how many runs |
| `source` | `source` | Scraping source adapter |
| `scraped_at` | `scraped_at` | ISO 8601 timestamp |
| `warnings` | `warnings` | Semicolon-separated list |

---

### contacts.csv

Each row is one contact linked to a lead. Narrower than `leads.csv` — intended for outreach.

| Column | Source field | Description |
|---|---|---|
| `domain` | `company.domain` | Links back to leads.csv |
| `company_name` | `company.name` | Company name |
| `tier` | `scoring.tier` | Outreach priority |
| `final_score` | `scoring.final_score` | Lead score |
| `contact_name` | `contact.name` | Full name |
| `contact_role` | `contact.role` | Job title |
| `contact_email` | `contact.email` | Email address |
| `email_confidence` | `contact.email_confidence` | 0.0–1.0 |
| `contact_linkedin` | `contact.linkedin_url` | LinkedIn profile URL |
| `contact_source` | `contact.source` | apollo / hunter / linkedin |
| `hq_city` | `company.hq_city` | Company city |
| `niche` | `company.niche` | Company industry |

---

### summary.json

```json
{
  "run_id": "run_001",
  "label": "BR mid-market data pipeline prospects — May 2026",
  "completed_at": "2026-05-12T10:30:00Z",

  "pipeline_counts": {
    "scraped": 150,
    "enriched": 130,
    "scored": 110,
    "deduped": 95,
    "stored": 80
  },

  "drop_summary": {
    "scraping_stage": { "missing_required_fields": 12, "low_confidence": 8 },
    "enrichment_stage": { "data_infrastructure_present": 8, "cnpj_inactive": 4, "data_engineering_hiring": 6 },
    "filtering_stage": { "hard_filter": 4, "score_below_threshold": 11 },
    "dedup_stage": { "duplicate_recent": 15 }
  },

  "tier_distribution": {
    "HOT": { "count": 22, "pct": 27.5 },
    "WARM": { "count": 38, "pct": 47.5 },
    "COLD": { "count": 20, "pct": 25.0 }
  },

  "score_distribution": {
    "min": 0.41,
    "max": 0.94,
    "mean": 0.68,
    "median": 0.71
  },

  "dedup_summary": {
    "new_companies": 65,
    "revisited_companies": 15,
    "score_improved": 8,
    "score_declined": 3,
    "score_stable": 4
  },

  "leads_with_verified_email": 54,
  "leads_with_cnpj_verified": 61,

  "breakdown_by_niche": {
    "fintech": 28,
    "healthtech": 18,
    "logtech": 14,
    "agritech": 10,
    "edtech": 10
  },

  "breakdown_by_city": {
    "São Paulo": 42,
    "Campinas": 12,
    "Belo Horizonte": 10,
    "Curitiba": 8,
    "Porto Alegre": 8
  },

  "top_leads": [
    {
      "domain": "converta.ai",
      "company_name": "Converta AI",
      "tier": "HOT",
      "final_score": 0.874,
      "niche": "fintech",
      "hq_city": "São Paulo",
      "contact_name": "Rafael Souza",
      "contact_role": "CTO",
      "contact_email": "rafael@converta.ai"
    }
  ]
}
```

---

## Output

```
outputs/
└── run_001/
    ├── run_config.json
    ├── raw_records.jsonl
    ├── enriched_records.jsonl
    ├── scored_records.jsonl
    ├── deduped_records.jsonl
    ├── dropped_records.jsonl
    ├── leads.csv               ← primary deliverable, sorted by score
    ├── contacts.csv            ← outreach-ready contact list
    └── summary.json            ← run statistics, read by Service 07
```

---

## Error Handling

| Failure | Behavior |
|---|---|
| `deduped_records.jsonl` empty | Empty CSVs and a summary with all zeros are written. Service 07 is still triggered. |
| Field missing from a record | Column written as empty string in CSV — never crashes the write |
| UTF-8 encoding error on a field | Field replaced with empty string, warning logged |
| Array field serialization fails | Field written as empty string |
| `dropped_records.jsonl` missing | Drop summary in `summary.json` shows zeros — not an error |
| CSV write fails mid-file | Partial file deleted, error logged, service halts |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OUTPUT_BASE_PATH` | `./outputs` | Root folder for run output |
| `TOP_LEADS_COUNT` | `10` | Number of top leads to include in summary.json |
| `REPORTING_SERVICE_URL` | `http://reporting-service:8006` | Service 07 trigger URL |
| `LOG_LEVEL` | `INFO` | Python logging level |

---

*Last updated: May 2026 · Service 06 — Storage*
