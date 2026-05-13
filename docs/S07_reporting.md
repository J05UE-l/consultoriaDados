# Prospecting Bot — Service 07

> Reporting Service  
> Architecture: Sequential Pipeline · Language: Python · Runtime: Docker

---

## Table of Contents

1. [Overview](#overview)
2. [Responsibilities](#responsibilities)
3. [Project Structure](#project-structure)
4. [Internal Logic](#internal-logic)
   - [Reading Input](#reading-input)
   - [Report Sections](#report-sections)
   - [Writing Output](#writing-output)
5. [Report Structure](#report-structure)
6. [Output](#output)
7. [Error Handling](#error-handling)
8. [Environment Variables](#environment-variables)

---

## Overview

Service 07 is the terminal service of the pipeline. It reads `summary.json` and `leads.csv` produced by Service 06 and generates a single human-facing markdown report — `report.md` — written into the run folder. This is the file a person reads to understand what a run produced, prioritize outreach, and decide whether to adjust parameters for the next run.

The service has no external dependencies beyond the files already on disk. No LLM, no browser, no API calls. It reads, formats, and writes.

The output format is markdown because it is immediately readable as plain text, renders cleanly in VS Code, Obsidian, GitHub, and any markdown viewer, and requires no installation to open.

---

## Responsibilities

- Read `summary.json` for run statistics
- Read `leads.csv` for top lead detail rows
- Generate a structured markdown report covering the full run
- Write the report to `report.md` in the run folder
- Print the report path and a one-line summary to stdout on completion

---

## Project Structure

```
reporting-service/
├── Dockerfile
├── requirements.txt
├── main.py              # Entry point — reads inputs, calls sections, writes report
├── reader.py            # Reads summary.json and leads.csv
└── sections/
    ├── header.py        # Run metadata block
    ├── funnel.py        # Pipeline stage counts and drop breakdown
    ├── tiers.py         # Tier distribution and score stats
    ├── top_leads.py     # Top leads table
    ├── improved.py      # Leads with score_direction = score_improved
    ├── breakdowns.py    # By niche and by city
    └── quality.py       # Enrichment quality stats
```

---

## Internal Logic

### Reading Input

The service reads two files from `outputs/{run_id}/`:

- `summary.json` — the primary source. Contains all aggregate statistics computed by Service 06. The reporting service does not recompute anything — it formats what is already there.
- `leads.csv` — read for the top leads section only, to retrieve full row detail for the highest-scoring records. The number of leads pulled from the CSV is controlled by `TOP_LEADS_COUNT`.

Both files are read fully into memory before any section is generated.

---

### Report Sections

The report is assembled section by section in a fixed order. Each section in `sections/` is a pure function that receives the summary data and returns a formatted markdown string. The main module concatenates all section strings and writes the result in a single file write.

**Section order:**

1. Header
2. Pipeline funnel
3. Tier distribution and score stats
4. Top leads table
5. Score-improved leads
6. Breakdown by niche
7. Breakdown by city
8. Enrichment quality

Each section is described in detail under [Report Structure](#report-structure).

---

### Writing Output

The assembled markdown string is written to `outputs/{run_id}/report.md` with UTF-8 encoding. After writing, the service prints the absolute file path and a one-line summary to stdout:

```
Report written: /app/outputs/run_001/report.md
run_001 — 80 leads stored (22 HOT, 38 WARM, 20 COLD) — top score: 0.874
```

This is the last action in the pipeline. No further trigger is sent.

---

## Report Structure

The following describes the content and purpose of each section in `report.md`.

---

### 1. Header

Displays the run identity and metadata. Gives immediate context without opening any other file.

Contains: `run_id`, `label`, `owner`, `completed_at`, and the full path to `leads.csv` and `contacts.csv` so the reader can open them directly from the report.

---

### 2. Pipeline Funnel

Shows how many records passed through each stage of the pipeline and how many were dropped at each stage with reasons. This is the first thing to read when diagnosing a run that produced fewer leads than expected.

The funnel is presented as a table with one row per stage: scraped, enriched, scored, deduped, stored. A second table lists every drop reason across all stages with its count.

Example shape:

```
Stage          In      Dropped     Out
Scraping       —       20          130
Enrichment     130     18          112
Filtering      112     15          97
Deduplication  97      15          82
Storage        82      0           82
```

Drop reason breakdown reads from the `drop_summary` block in `summary.json`.

---

### 3. Tier Distribution and Score Stats

Shows how the stored leads are distributed across tiers and the score distribution across all stored leads.

Tier distribution is presented as a small table with count and percentage per tier. Score distribution shows min, max, mean, and median scores. Together these give a sense of the overall quality of the run — a run where most leads land in WARM and the mean is 0.68 is healthier than one where most leads are COLD with a mean of 0.45.

---

### 4. Top Leads Table

A markdown table of the top N leads by `final_score`, pulled from `leads.csv`. Each row shows the fields most relevant for a first outreach decision.

Columns in the table: `company_name`, `tier`, `final_score`, `niche`, `hq_city`, `headcount_range`, `contact_name`, `contact_role`, `contact_email`, `cnpj_verified`, `linkedin_url`.

N is controlled by `TOP_LEADS_COUNT` (default: 15). The table is sorted by `final_score` descending — the best lead is always the first row.

---

### 5. Score-Improved Leads

A dedicated section listing only leads flagged with `score_direction: score_improved` from the deduplication stage. These are companies that appeared in a previous run and now score significantly higher — their situation has changed in a positive direction since they were last evaluated.

This section is only rendered if there are one or more improved leads. If none exist, the section is omitted entirely.

For each improved lead, the section shows: company name, previous score, new score, delta, tier, and contact name and role if available. These leads deserve outreach priority even if their absolute score is not the highest in the run.

---

### 6. Breakdown by Niche

A ranked table of lead counts by niche, derived from `breakdown_by_niche` in `summary.json`. Shows which industries the run yielded the most results from. Useful for calibrating niche weights in the next run's config — if agritech consistently produces few results, it may not be worth including as a target niche.

---

### 7. Breakdown by City

A ranked table of lead counts by city, derived from `breakdown_by_city` in `summary.json`. Useful for identifying geographic concentration in results and for planning region-specific outreach campaigns.

---

### 8. Enrichment Quality

A summary of how complete the enrichment data is across all stored leads. Answers the question: how actionable are these leads without any additional manual research?

Metrics shown:

| Metric | Source field |
|---|---|
| Leads with verified email | `leads_with_verified_email` |
| Leads with CNPJ verified | `leads_with_cnpj_verified` |
| Leads with contact found | count of leads where `contact_name` is not null |
| Leads with LinkedIn URL | count of leads where `linkedin_url` is not null |
| Leads with tech stack data | count of leads where `tech_stack_detected` is not empty |
| Leads with job posting data | count of leads where `total_open_roles` is not null |

Each metric is shown as a count and a percentage of total stored leads. A run where 80% of leads have a verified email and CNPJ is immediately more actionable than one where only 30% do — this section makes that visible at a glance.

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
    ├── leads.csv
    ├── contacts.csv
    ├── summary.json
    └── report.md               ← generated by this service
```

`report.md` is the last file written in the pipeline. A completed run folder always contains it.

---

## Error Handling

| Failure | Behavior |
|---|---|
| `summary.json` missing | Service halts and logs — cannot generate a report without it |
| `leads.csv` missing | Top leads section is omitted, rest of report is generated from `summary.json` |
| A section raises an exception | That section is replaced with a short error note inline in the report, other sections are unaffected |
| `report.md` write fails | Error logged with full path — no retry, since this is the terminal service |
| No leads stored (empty run) | Report is still generated with zeroes and a note that no leads passed the pipeline |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OUTPUT_BASE_PATH` | `./outputs` | Root folder for run output |
| `TOP_LEADS_COUNT` | `15` | Number of top leads to include in the report table |
| `LOG_LEVEL` | `INFO` | Python logging level |

---

*Last updated: May 2026 · Service 07 — Reporting*
