# Prospecting Bot — Service 05

> Deduplication Service  
> Architecture: Sequential Pipeline · Language: Python · Runtime: Docker

---

## Table of Contents

1. [Overview](#overview)
2. [Responsibilities](#responsibilities)
3. [Project Structure](#project-structure)
4. [Internal Logic](#internal-logic)
   - [Reading Input](#reading-input)
   - [Loading the Registry](#loading-the-registry)
   - [Domain Normalization](#domain-normalization)
   - [Primary Lookup — Domain](#primary-lookup--domain)
   - [Secondary Lookup — CNPJ](#secondary-lookup--cnpj)
   - [Freshness Check](#freshness-check)
   - [Score Delta Detection](#score-delta-detection)
   - [Registry Update](#registry-update)
   - [Writing Output](#writing-output)
   - [Saving the Registry](#saving-the-registry)
   - [Pipeline Trigger](#pipeline-trigger)
5. [Deduplication Registry Schema](#deduplication-registry-schema)
6. [Deduped Record Schema](#deduped-record-schema)
7. [Output](#output)
8. [Error Handling](#error-handling)
9. [Environment Variables](#environment-variables)

---

## Overview

Service 05 is the cross-run memory of the bot. Earlier in the pipeline, within-run deduplication was handled implicitly — scraping adapters track domains they have already extracted during the current run and do not extract the same company twice. Service 05 goes further: it checks every scored lead against the full history of all previous runs, decides whether it is new, stale enough to revisit, or a recent duplicate to discard.

The entire registry lives in a single JSON file on disk. There is no database, no Redis, and no external dependency — just a dictionary loaded into memory at the start of each run and saved back at the end.

---

## Responsibilities

- Read all scored records from `scored_records.jsonl`
- Load the global deduplication registry from `dedup_registry.json`
- Check each record against the registry by domain (primary) and CNPJ (secondary)
- Apply the freshness window to decide whether a known company should be re-evaluated
- Detect significant score changes on revisited companies
- Update the registry with new or revisited records
- Write passing records to `deduped_records.jsonl`
- Save the updated registry back to disk
- Trigger Service 06 on completion

---

## Project Structure

```
dedup-service/
├── main.py              # Entry point
├── reader.py            # Reads scored_records.jsonl
├── registry.py          # Loads, queries, and updates dedup_registry.json
├── normalizer.py        # Normalizes domain strings before lookup
├── freshness.py         # Checks last_seen_at against freshness window
├── delta.py             # Computes score delta on revisited records
├── writer.py            # Writes to deduped_records.jsonl
└── trigger.py           # HTTP POST to storage service
```

---

## Internal Logic

### Reading Input

The service reads `outputs/{run_id}/scored_records.jsonl` line by line. Records are processed one at a time in sequence.

---

### Loading the Registry

Before processing any record, the service loads `dedup_registry.json` from the shared output directory into memory as a Python dictionary. If the file does not exist (first ever run), the service initializes an empty dictionary and proceeds. The registry is held in memory for the entire run and written back to disk only at the end.

The registry is keyed by normalized domain. A secondary index keyed by CNPJ is built in memory from the same data at load time, to enable fast CNPJ lookups without scanning the full registry.

---

### Domain Normalization

Before any lookup, the domain extracted from the record is normalized to a canonical form. This strips the protocol, the `www` prefix, any subdomain, and any path — leaving only the root domain and TLD.

Examples of what normalization handles:

- `www.converta.ai` → `converta.ai`
- `app.converta.ai` → `converta.ai`
- `https://converta.ai/sobre` → `converta.ai`
- `converta.ai` → `converta.ai` (unchanged)

This ensures that a company appearing as `app.converta.ai` in one run and `www.converta.ai` in another is correctly identified as the same entity.

---

### Primary Lookup — Domain

The normalized domain is checked against the registry dictionary. This is an O(1) in-memory lookup. The result is one of two states:

- **Not found** — the company has never been seen before. Proceed to CNPJ check to confirm it is not a known company under a different domain.
- **Found** — the company is in the registry. Proceed to the freshness check.

---

### Secondary Lookup — CNPJ

If the domain is not found in the registry but the record has a verified CNPJ, the service checks the in-memory CNPJ index. This catches companies that have rebranded, switched domains, or been picked up under a different URL by a different source adapter.

If the CNPJ is found in the index, the record is treated as a known company under a new domain. The new domain is added to the registry entry and the record proceeds to the freshness check.

If neither the domain nor the CNPJ is found, the record is genuinely new. It proceeds directly to registration and emission.

---

### Freshness Check

When a record is identified as known (by domain or CNPJ), the service computes how long ago the company was last processed using the `last_seen_at` field in the registry entry.

- **Recent** — last seen within the freshness window (default: 90 days). The record is dropped with `drop_reason: "duplicate_recent"`.
- **Stale** — last seen beyond the freshness window. The record is re-included with `revisit: true` and proceeds to score delta detection.

The freshness window is configurable via `FRESHNESS_WINDOW_DAYS`. Setting it to `0` disables freshness — all known companies are always dropped regardless of when they were last seen.

---

### Score Delta Detection

For records that are stale and being re-included, the service computes the absolute difference between the new `final_score` and the `last_score` stored in the registry.

If the delta equals or exceeds `SCORE_DELTA_THRESHOLD` (default: `0.15`), the change is considered significant. The direction (improved or declined) and the delta value are both attached to the record.

| Delta | Flag | Meaning |
|---|---|---|
| ≥ threshold, upward | `score_improved` | Company is now a stronger prospect |
| ≥ threshold, downward | `score_declined` | Something changed negatively |
| < threshold | `score_stable` | No meaningful change since last run |

This information is surfaced in the output record and in the reporting service so that improved leads can be prioritized by human reviewers.

---

### Registry Update

For new records, a new entry is created in the registry dictionary with the current run's metadata. For revisited records, the existing entry is updated with the new `last_seen_at`, `last_score`, `last_tier`, `last_run_id`, and an incremented `times_seen` counter.

Registry updates happen in memory during the run. The updated dictionary is not written to disk until all records have been processed — this avoids partial writes if the service is interrupted mid-run.

---

### Writing Output

Records that are new or stale are written to `deduped_records.jsonl` with a `dedup` block appended. Records that are recent duplicates are written to `dropped_records.jsonl` with the drop reason.

---

### Saving the Registry

After all records have been processed, the in-memory registry dictionary is serialized to JSON and written back to `dedup_registry.json`. This is an atomic overwrite — the file is written to a temporary path and then renamed to replace the existing file. This prevents a crash during the write from corrupting the registry.

---

### Pipeline Trigger

After the registry is saved, the service sends an HTTP POST to Service 06 with the `run_id`.

---

## Deduplication Registry Schema

The registry is a flat JSON object keyed by normalized domain. Each value is a metadata object for that company.

```json
{
  "converta.ai": {
    "first_seen_at": "2026-05-12T10:24:20Z",
    "last_seen_at": "2026-05-12T10:24:20Z",
    "last_run_id": "run_001",
    "last_score": 0.874,
    "last_tier": "HOT",
    "cnpj": "12345678000199",
    "times_seen": 1
  },
  "logbr.io": {
    "first_seen_at": "2026-05-12T10:25:00Z",
    "last_seen_at": "2026-05-12T10:25:00Z",
    "last_run_id": "run_001",
    "last_score": 0.791,
    "last_tier": "WARM",
    "cnpj": null,
    "times_seen": 1
  }
}
```

---

## Deduped Record Schema

The full scored record is preserved. A `dedup` block is appended.

```json
{
  "run_id": "run_001",
  "company": { },
  "contact": { },
  "tech_stack": { },
  "cnpj_verification": { },
  "job_postings": { },
  "scoring": { },
  "dedup": {
    "status": "new",
    "revisit": false,
    "first_seen_at": "2026-05-12T10:24:20Z",
    "last_seen_at": null,
    "times_seen": 1,
    "previous_score": null,
    "score_delta": null,
    "score_direction": null,
    "drop_reason": null
  }
}
```

### Revisited record example

```json
"dedup": {
  "status": "revisit",
  "revisit": true,
  "first_seen_at": "2025-12-01T08:10:00Z",
  "last_seen_at": "2025-12-01T08:10:00Z",
  "times_seen": 2,
  "previous_score": 0.71,
  "score_delta": 0.164,
  "score_direction": "score_improved",
  "drop_reason": null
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
    ├── dropped_records.jsonl    ← updated with duplicate drops
    └── deduped_records.jsonl   ← one record per line, ready for storage

dedup_registry.json              ← lives at OUTPUT_BASE_PATH root, shared across runs
```

Note that `dedup_registry.json` lives at the root of `OUTPUT_BASE_PATH`, not inside a specific run folder. It is the only file in the pipeline that persists across runs.

---

## Error Handling

| Failure | Behavior |
|---|---|
| Registry file missing | Initialized as empty dictionary, run proceeds |
| Domain field null | CNPJ used as sole key; if both null, record treated as new with warning |
| CNPJ field null | Secondary lookup skipped, domain-only dedup applied |
| Registry write fails | Retried once; if second attempt fails, error is logged and old registry is preserved |
| Freshness window not set | Defaults to 90 days |
| Score delta field missing from registry | Delta check skipped, `score_direction: null` |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OUTPUT_BASE_PATH` | `./outputs` | Root folder for run output and registry |
| `FRESHNESS_WINDOW_DAYS` | `90` | Days before a seen company is eligible for re-evaluation |
| `SCORE_DELTA_THRESHOLD` | `0.15` | Minimum score change to flag as significant |
| `STORAGE_SERVICE_URL` | `http://storage-service:8005` | Service 06 trigger URL |
| `LOG_LEVEL` | `INFO` | Python logging level |

---

*Last updated: May 2026 · Service 05 — Deduplication*
