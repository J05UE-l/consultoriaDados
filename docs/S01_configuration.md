# Prospecting Bot — Service 01

> Configuration Service  
> Architecture: Sequential Pipeline · Language: Python · Runtime: Docker

---

## Table of Contents

1. [Overview](#overview)
2. [Responsibilities](#responsibilities)
3. [Project Structure](#project-structure)
4. [Internal Logic](#internal-logic)
   - [Receiving the Payload](#receiving-the-payload)
   - [Layer 1 — Schema Validation](#layer-1--schema-validation)
   - [Layer 2 — Business Logic Validation](#layer-2--business-logic-validation)
   - [Field Derivation](#field-derivation)
   - [Run Folder Initialization](#run-folder-initialization)
   - [Pipeline Trigger](#pipeline-trigger)
5. [Input JSON Schema](#input-json-schema)
6. [Field Reference](#field-reference)
7. [Validation Rules](#validation-rules)
8. [Output](#output)
9. [Environment Variables](#environment-variables)

---

## Overview

Service 01 is the entry point of the pipeline. It receives the input JSON file, validates it, derives any computed fields, initializes the run folder structure on disk, and triggers the scraping service. No scraping run begins without passing through this service.

---

## Responsibilities

- Accept and parse the input JSON payload
- Validate schema correctness and business logic
- Derive computed fields that downstream services depend on
- Create the run output folder and write the validated config to disk
- Trigger Service 02 via HTTP POST
- Return a run status to the caller

---

## Project Structure

```
config-service/
├── main.py                  # FastAPI entry point
├── models/
│   ├── config.py            # Pydantic models for the full input schema
│   └── validators.py        # Business logic validation beyond schema
├── deriver.py               # Computes derived fields from raw inputs
├── initializer.py           # Creates run folder and writes run_config.json
├── trigger.py               # HTTP POST to scraping service
└── config.py                # Service settings
```

---

## Internal Logic

### Receiving the Payload

The service exposes a single HTTP endpoint that accepts the input JSON file. The payload is parsed immediately into a Pydantic model. If the JSON is malformed before validation even begins, a `400` is returned with the parse error.

---

### Layer 1 — Schema Validation

Pydantic checks every field for correct types, required presence, and format. This layer catches structural problems — wrong types, missing required keys, out-of-range values. It fails fast and returns the full list of offending fields in a single response so the caller can fix everything at once.

Rules enforced at this layer:

- All required fields are present
- Numeric fields are within valid ranges (`min_confidence_score` between 0.0 and 1.0)
- Array fields that require minimum entries have them (`niches`, `positive_signals`, `negative_signals` each need at least one entry)
- `scoring_weights` values are all floats between 0.0 and 1.0
- `sources` contains only recognized adapter names
- `created_at` is a valid ISO 8601 timestamp

---

### Layer 2 — Business Logic Validation

Applied after schema validation passes. These are rules that require understanding relationships between fields, not just individual field types.

Rules enforced at this layer:

- `scoring_weights` must sum to exactly `1.0`
- `operation_years.min` must be strictly less than `operation_years.max`
- `company_size.headcount_min` must be strictly less than `headcount_max`
- All entries in `reject_if_missing` must also appear in `required_fields`
- All entries in `sources` must correspond to registered adapter names in the service config
- `positive_signals` and `negative_signals` must each contain at least three entries

If any of these fail, a `422` is returned with a plain-language explanation per failing rule.

---

### Field Derivation

After both validation layers pass, the service derives fields that downstream services need but that the caller should not have to compute manually.

**Founded year bounds** — derived from `operation_years` and the current date:

```
founded_year_min = current_year - operation_years.max
founded_year_max = current_year - operation_years.min
```

If the caller explicitly provided `hard_filters.founded_year_min` or `hard_filters.founded_year_max`, those override the derived values. Otherwise, the derived values are injected into the `hard_filters` block before saving.

This ensures the downstream services always have explicit year bounds to work with and never need to re-derive them from `operation_years`.

---

### Run Folder Initialization

Once the config is validated and enriched with derived fields, the service creates the run's output folder and writes the config to disk.

**Folder structure created:**

```
outputs/
└── run_001/
    └── run_config.json
```

The `run_config.json` file is the validated, fully-derived config — not the raw input. It is what every downstream service reads to understand the parameters of this run. Subsequent services never touch the original input file.

If a folder for the given `run_id` already exists, the service returns a `409 Conflict` and does not overwrite it. Run IDs must be unique.

---

### Pipeline Trigger

After the folder is initialized, the service sends an HTTP POST to Service 02 with the full validated config as the body. It waits for a `202 Accepted` response before returning to the caller. If Service 02 is unreachable, the trigger is retried three times with exponential backoff before returning a `503` to the caller.

The caller receives the `run_id` and a `202 Accepted` immediately after the trigger is confirmed. The rest of the pipeline runs asynchronously from that point.

---

## Input JSON Schema

```json
{
  "run_id": "run_001",
  "meta": {
    "label": "BR mid-market data pipeline prospects — May 2026",
    "created_at": "2026-05-12T00:00:00Z",
    "owner": "your-name"
  },
  "icp": {
    "company_size": { "headcount_min": 40, "headcount_max": 100 },
    "operation_years": { "min": 3, "max": 6 },
    "geography": {
      "country": "Brazil",
      "regions": [],
      "cities": [],
      "exclude_regions": []
    },
    "niches": [
      "fintech", "healthtech", "agritech", "logtech",
      "edtech", "legaltech", "insurtech",
      "contabilidade digital", "gestão empresarial B2B"
    ],
    "exclude_niches": [
      "crypto", "NFT", "adtech",
      "influencer marketing", "entretenimento", "eventos"
    ],
    "languages": ["pt-BR"]
  },
  "llm_context": {
    "objective": "Find mid-sized Brazilian companies in crisis-resistant niches that are accumulating operational data but have no dedicated data infrastructure or data engineering team.",
    "persona": "You are a B2B sales researcher prospecting for a data engineering consultancy targeting CTOs and technical decision-makers.",
    "positive_signals": [
      "Company has engineering team but no data engineer in headcount",
      "Job postings mention analytics or BI without a dedicated data role",
      "Uses cloud infrastructure without a data pipeline layer",
      "Relies on spreadsheets or manual exports for reporting",
      "Grew headcount significantly in the last 2 years"
    ],
    "negative_signals": [
      "Already employs a Data Engineer or Analytics Engineer",
      "Tech stack includes Snowflake, Databricks, dbt, or Airflow",
      "Company is itself a data or analytics consultancy",
      "No verifiable operational presence in Brazil",
      "Recent news of mass layoffs or financial distress"
    ],
    "scoring_weights": {
      "niche_fit": 0.35,
      "absence_of_data_infrastructure": 0.30,
      "size_fit": 0.20,
      "seniority_of_contact": 0.15
    }
  },
  "scraping": {
    "sources": ["linkedin", "crunchbase", "google"],
    "max_results_per_source": 50,
    "contact_roles": [
      "CTO", "VP of Engineering", "Head of Engineering",
      "Tech Lead", "Co-founder", "Director de Tecnologia"
    ],
    "required_fields": [
      "company_name", "domain", "founded_year",
      "headcount_range", "niche", "linkedin_url"
    ],
    "optional_fields": [
      "contact_email", "contact_linkedin", "tech_stack_signals",
      "recent_job_postings", "funding_stage", "hq_city"
    ]
  },
  "guardrails": {
    "min_confidence_score": 0.7,
    "require_verifiable_founding_date": true,
    "founding_date_accepted_sources": [
      "crunchbase", "linkedin_about", "cnpj_registration", "official_website"
    ],
    "require_linkedin_presence": true,
    "reject_if_missing": [
      "company_name", "domain", "founded_year", "headcount_range", "linkedin_url"
    ],
    "flag_if_missing": ["contact_name", "contact_role", "niche"],
    "hard_filters": {
      "headcount_min": 40,
      "headcount_max": 100,
      "country": "Brazil"
    }
  }
}
```

---

## Field Reference

### `meta`

| Field | Type | Required | Description |
|---|---|---|---|
| `label` | string | no | Human-readable run name |
| `created_at` | ISO 8601 | yes | Config creation timestamp |
| `owner` | string | no | Who triggered the run |

### `icp`

| Field | Type | Required | Description |
|---|---|---|---|
| `company_size.headcount_min` | int | yes | Minimum employee count |
| `company_size.headcount_max` | int | yes | Maximum employee count |
| `operation_years.min` | int | yes | Minimum years in operation |
| `operation_years.max` | int | yes | Maximum years in operation |
| `geography.country` | string | yes | Target country |
| `geography.regions` | array | no | Restrict to regions (empty = all) |
| `geography.exclude_regions` | array | no | Explicitly excluded regions |
| `niches` | array | yes | Target industries (min 1) |
| `exclude_niches` | array | no | Disqualifying industries |
| `languages` | array | no | Language filter for sources |

### `llm_context`

| Field | Type | Required | Description |
|---|---|---|---|
| `objective` | string | yes | Natural language task for the LLM |
| `persona` | string | yes | Role the LLM adopts during scraping |
| `positive_signals` | array | yes | Signals that raise a lead's score (min 3) |
| `negative_signals` | array | yes | Signals that disqualify a lead (min 3) |
| `scoring_weights` | object | yes | Per-dimension weights — must sum to 1.0 |

### `scraping`

| Field | Type | Required | Description |
|---|---|---|---|
| `sources` | array | yes | Active adapters |
| `max_results_per_source` | int | no | Per-source cap (default: 50) |
| `contact_roles` | array | yes | Target job titles |
| `required_fields` | array | yes | Fields every record must have |
| `optional_fields` | array | no | Fields to extract if available |

### `guardrails`

| Field | Type | Required | Description |
|---|---|---|---|
| `min_confidence_score` | float | yes | LLM confidence floor (0.0–1.0) |
| `require_verifiable_founding_date` | bool | yes | Founding year must come from an accepted source |
| `founding_date_accepted_sources` | array | yes | Trusted sources for founding year |
| `require_linkedin_presence` | bool | yes | Company must have a LinkedIn page |
| `reject_if_missing` | array | yes | Missing any of these → record dropped |
| `flag_if_missing` | array | no | Missing any of these → record flagged |
| `hard_filters` | object | yes | Absolute bounds applied before scoring |

---

## Validation Rules

| Rule | Layer | Behavior on failure |
|---|---|---|
| Required fields present | Schema | `422` with field path |
| Correct types | Schema | `422` with field path |
| `scoring_weights` sum to 1.0 | Business | `422` with explanation |
| `operation_years.min < max` | Business | `422` with explanation |
| `headcount_min < headcount_max` | Business | `422` with explanation |
| `reject_if_missing` ⊆ `required_fields` | Business | `422` with explanation |
| `sources` all registered | Business | `422` with explanation |
| Run ID already exists on disk | Filesystem | `409 Conflict` |
| Service 02 unreachable after 3 retries | Network | `503` |

---

## Output

```
outputs/
└── run_001/
    └── run_config.json      ← validated config with derived fields injected
```

The `run_config.json` written to disk is the single source of truth for this run. All downstream services read from it. It includes the original input fields plus:

- `hard_filters.founded_year_min` — derived from `operation_years.max`
- `hard_filters.founded_year_max` — derived from `operation_years.min`

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `SCRAPING_SERVICE_URL` | `http://scraping-service:8001` | Service 02 trigger URL |
| `OUTPUT_BASE_PATH` | `./outputs` | Root folder for all run output |
| `TRIGGER_RETRY_COUNT` | `3` | Retries before returning 503 |
| `LOG_LEVEL` | `INFO` | Python logging level |

---

*Last updated: May 2026 · Service 01 — Configuration*
