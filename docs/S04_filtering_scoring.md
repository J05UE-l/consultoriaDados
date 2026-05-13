# Prospecting Bot — Service 04

> Filtering & Scoring Service  
> Architecture: Sequential Pipeline · Language: Python · Runtime: Docker

---

## Table of Contents

1. [Overview](#overview)
2. [Responsibilities](#responsibilities)
3. [Project Structure](#project-structure)
4. [Internal Logic](#internal-logic)
   - [Reading Input](#reading-input)
   - [Hard Filter Gate](#hard-filter-gate)
   - [Scoring Engine](#scoring-engine)
   - [Tier Classification](#tier-classification)
   - [Evidence Generation](#evidence-generation)
   - [Writing Output](#writing-output)
   - [Pipeline Trigger](#pipeline-trigger)
5. [Scoring Dimensions](#scoring-dimensions)
   - [Dimension 1 — Niche Fit](#dimension-1--niche-fit)
   - [Dimension 2 — Absence of Data Infrastructure](#dimension-2--absence-of-data-infrastructure)
   - [Dimension 3 — Size Fit](#dimension-3--size-fit)
   - [Dimension 4 — Seniority of Contact](#dimension-4--seniority-of-contact)
   - [Final Score Calculation](#final-score-calculation)
6. [Tier Classification Table](#tier-classification-table)
7. [Scored Record Schema](#scored-record-schema)
8. [Output](#output)
9. [Error Handling](#error-handling)
10. [Environment Variables](#environment-variables)

---

## Overview

Service 04 is the decision layer of the pipeline. It reads enriched records from Service 03, applies a final round of hard filters, scores each record across four weighted dimensions, classifies leads into tiers, and writes scored records to disk. Every record that exits this service is a qualified, ranked lead.

---

## Responsibilities

- Read all records from `enriched_records.jsonl`
- Apply the final hard filter gate
- Score each passing record across four dimensions
- Compute a weighted composite final score
- Classify each lead into a tier
- Attach a plain-language evidence string per scoring dimension
- Write scored records to `scored_records.jsonl`
- Trigger Service 05 on completion

---

## Project Structure

```
filtering-service/
├── main.py                      # Entry point
├── reader.py                    # Reads enriched_records.jsonl
├── hard_filter.py               # Final hard filter gate
├── scoring/
│   ├── engine.py                # Orchestrates all dimensions, computes final_score
│   ├── niche_fit.py             # Dimension 1
│   ├── data_infrastructure.py   # Dimension 2
│   ├── size_fit.py              # Dimension 3
│   └── seniority.py             # Dimension 4
├── tier_classifier.py           # Assigns HOT / WARM / COLD
├── evidence.py                  # Generates plain-language evidence per dimension
├── writer.py                    # Writes to scored_records.jsonl
└── trigger.py                   # HTTP POST to deduplication service
```

---

## Internal Logic

### Reading Input

The service reads `outputs/{run_id}/enriched_records.jsonl` line by line. It also reads `run_config.json` to access the `scoring_weights` and `hard_filters` blocks, which drive both the filter gate and the scoring engine. Records are processed one at a time.

---

### Hard Filter Gate

Before any scoring occurs, each record passes through a final hard filter check. This gate enforces the absolute bounds from `hard_filters` in the config. Most disqualifications should have been caught upstream, but this gate ensures nothing leaks through due to enrichment job failures or null fields.

**Conditions checked:**

- Headcount range must overlap with `[headcount_min, headcount_max]`
- `cnpj_verification.opening_year` (or `company.founded_year` if CNPJ not verified) must fall within `[founded_year_min, founded_year_max]`
- `cnpj_verification.status` must equal `ATIVA` if verification was successful
- `tech_stack.data_infrastructure_present` must be `false`
- `job_postings.data_engineering_hiring` must be `false`
- `company.location` must match the configured country

**Headcount range parsing:** Source data gives ranges as strings (e.g. `"51-200"`). The gate parses both bounds and checks for overlap with the configured window. A range of `"51-200"` passes a `40–100` window because they overlap. This is intentional — headcount ranges from external sources are approximations. A strict mode is available via `HEADCOUNT_OVERLAP_STRICT` that requires the full range to fall within the window.

Records failing any condition are written to `dropped_records.jsonl` with the specific filter condition that failed.

---

### Scoring Engine

Each record that passes the hard filter is scored across four independent dimensions. Each dimension produces a score between `0.0` and `1.0`. The four dimension scores are then combined into a single `final_score` using the `scoring_weights` from the config.

The dimensions are scored independently and in parallel — no dimension depends on the result of another.

---

### Tier Classification

Once `final_score` is computed, the tier classifier assigns a label based on fixed thresholds:

- `0.80 – 1.00` → `HOT`
- `0.60 – 0.79` → `WARM`
- `0.40 – 0.59` → `COLD`
- Below `0.40` → dropped before emission

Records that score below `0.40` passed all hard filters but do not have enough positive signal to be actionable. They are written to `dropped_records.jsonl` with `drop_reason: "score_below_threshold"`.

---

### Evidence Generation

For each scored dimension, `evidence.py` generates a short plain-language string explaining the score. This string is stored alongside the numeric score in the output record so human reviewers can understand why a lead scored the way it did without inspecting raw fields.

Examples:

- `"Company niche 'fintech' is an exact match to the target niche list."`
- `"No data infrastructure detected. Positive signals: AWS, Metabase. No data engineering hiring."`
- `"Estimated headcount 55, 15 away from window center of 70."`
- `"Contact is CTO with verified email (confidence 0.91)."`

---

### Writing Output

Records that pass the score threshold are written to `scored_records.jsonl`. The full enriched record is preserved and a `scoring` block is appended with the final score, tier, per-dimension breakdown, and evidence strings.

---

### Pipeline Trigger

Once all records are processed, the service sends an HTTP POST to Service 05 with the `run_id`.

---

## Scoring Dimensions

### Dimension 1 — Niche Fit

**Weight:** `0.35`

Measures alignment between the company's detected niche and the target niche list in the config.

**Scoring logic:**

The company's niche field is first checked for an exact string match against `icp.niches`. If an exact match is found, the score is `1.0`. If no exact match is found, the niche string is sent to Ollama with a short classification prompt asking it to return a similarity score between `0.0` and `1.0` relative to the target niche list. This handles cases where a source labels a company as `"software financeiro"` instead of `"fintech"`.

| Condition | Score |
|---|---|
| Exact match to target niche | 1.00 |
| Semantically close (LLM judgment) | 0.65 – 0.85 |
| Neutral — not in target or exclude list | 0.40 |
| Niche field is null | 0.30 |

If the niche matches `exclude_niches`, the record was already dropped at the hard filter gate and never reaches scoring.

---

### Dimension 2 — Absence of Data Infrastructure

**Weight:** `0.30`

Measures how strongly the available evidence supports that the company lacks existing data infrastructure. This is an additive model — each piece of positive evidence contributes independently.

**Scoring logic:**

The score starts at `0.0` and increments based on what the enrichment jobs found:

- No negative stack signals detected: `+0.50`
- Positive stack signals found: `+0.20`
- No data engineering roles in job postings: `+0.20`
- Data-adjacent roles found (they feel the pain): `+0.10`

The total is capped at `1.0`. A record with all four conditions met scores `1.0`. A record where only the absence of negative signals is confirmed (the tech stack job failed entirely) scores `0.50`.

---

### Dimension 3 — Size Fit

**Weight:** `0.20`

Measures how well the company's estimated headcount aligns with the target range. Uses linear distance decay from the center of the configured window.

**Scoring logic:**

The center and half-range of the window are derived from `headcount_min` and `headcount_max`. The company's headcount is estimated by taking the midpoint of its headcount range string. The score is `1.0` at the center and decays linearly to `0.0` at the edges.

```
center     = (headcount_min + headcount_max) / 2
half_range = (headcount_max - headcount_min) / 2
score      = 1.0 - (|estimated_headcount - center| / half_range)
```

Companies at exactly the edge of the window receive a floor score of `0.20` rather than `0.0` — they passed the hard filter so they deserve partial credit.

---

### Dimension 4 — Seniority of Contact

**Weight:** `0.15`

Measures how closely the found contact matches the target decision-maker profile.

**Scoring logic:**

The contact's role is matched against a fixed lookup table ordered by purchase decision-making authority:

| Role | Score |
|---|---|
| CTO | 1.00 |
| VP of Engineering | 0.90 |
| Head of Engineering | 0.80 |
| Co-founder (technical) | 0.75 |
| Tech Lead | 0.60 |
| Co-founder (non-technical) | 0.40 |
| Other engineering role | 0.30 |
| No contact found | 0.10 |

A small bonus of `+0.05` (capped at `1.0`) is applied if the contact has a verified email with confidence above `0.85`.

---

### Final Score Calculation

The final score is the dot product of the dimension score vector and the weight vector from the config:

```
final_score = (niche_fit_score        × weights.niche_fit)
            + (data_infra_score       × weights.absence_of_data_infrastructure)
            + (size_fit_score         × weights.size_fit)
            + (seniority_score        × weights.seniority_of_contact)
```

Because `scoring_weights` are validated to sum to `1.0` in Service 01, the result is always in the `0.0–1.0` range without any additional normalization.

---

## Tier Classification Table

| Tier | Score Range | Meaning |
|---|---|---|
| `HOT` | 0.80 – 1.00 | Strong fit across dimensions. Prioritize for outreach. |
| `WARM` | 0.60 – 0.79 | Good fit with one weak dimension. Worth pursuing. |
| `COLD` | 0.40 – 0.59 | Marginal fit. Include but deprioritize. |
| Dropped | < 0.40 | Insufficient signal. Not forwarded to storage. |

---

## Scored Record Schema

```json
{
  "run_id": "run_001",
  "source": "crunchbase",
  "scraped_at": "2026-05-12T10:22:00Z",
  "enriched_at": "2026-05-12T10:24:15Z",
  "scored_at": "2026-05-12T10:24:18Z",
  "enriched": true,
  "warnings": [],
  "company": { },
  "contact": { },
  "tech_stack": { },
  "cnpj_verification": { },
  "job_postings": { },
  "scoring": {
    "final_score": 0.874,
    "tier": "HOT",
    "hard_filter_passed": true,
    "drop_reason": null,
    "dimensions": {
      "niche_fit": {
        "score": 1.00,
        "weight": 0.35,
        "contribution": 0.350,
        "evidence": "Company niche 'fintech' is an exact match to the target niche list."
      },
      "absence_of_data_infrastructure": {
        "score": 0.80,
        "weight": 0.30,
        "contribution": 0.240,
        "evidence": "No negative stack signals. Positive signals: AWS, Metabase. No data engineering hiring detected."
      },
      "size_fit": {
        "score": 0.67,
        "weight": 0.20,
        "contribution": 0.134,
        "evidence": "Estimated headcount 55, 15 away from window center of 70."
      },
      "seniority_of_contact": {
        "score": 1.00,
        "weight": 0.15,
        "contribution": 0.150,
        "evidence": "Contact is CTO with verified email (confidence 0.91)."
      }
    }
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
    ├── enriched_records.jsonl
    ├── dropped_records.jsonl    ← updated with filter and score-threshold drops
    └── scored_records.jsonl    ← one scored record per line
```

---

## Error Handling

| Failure | Behavior |
|---|---|
| Ollama unavailable for niche classification | Falls back to exact string match only; score capped at 0.65 |
| Headcount range string unrecognizable | Size fit scored at 0.30, warning added |
| Contact role not in lookup table | Mapped to "Other engineering role" (0.30) |
| Scoring produces an invalid value | Record dropped, full record dumped to error log |
| Config not readable from disk | Service halts and logs — cannot score without weights |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OUTPUT_BASE_PATH` | `./outputs` | Root folder for run output |
| `OLLAMA_HOST` | `ollama` | Shared Ollama container |
| `OLLAMA_PORT` | `11434` | Ollama API port |
| `OLLAMA_MODEL` | `qwen2.5:14b` | Model for niche classification |
| `MIN_FINAL_SCORE` | `0.40` | Drop threshold |
| `HEADCOUNT_OVERLAP_STRICT` | `false` | Require full range within window |
| `DEDUP_SERVICE_URL` | `http://dedup-service:8004` | Service 05 trigger URL |
| `LOG_LEVEL` | `INFO` | Python logging level |

---

*Last updated: May 2026 · Service 04 — Filtering & Scoring*
