# Mock Input Data — Pipeline Testing Guide

This folder and `outputs/run_mock_test/` contain a complete set of mocked files so you can test every stage of the prospecting pipeline without hitting external APIs or scraping live sites.

---

## Test Results

All service unit tests pass:

| Service | Tests Passed |
|---|---|
| config-service | 26 |
| scraping-service | 20 |
| enrichment-service | 23 |
| filtering-service | 37 |
| dedup-service | 23 |
| storage-service | 18 |
| reporting-service | 24 |
| **Total** | **171** |

---

## Mock Files Overview

### 1. Initial Input

**File:** `inputs/run_config_example.json`

A valid payload for `POST /config/run`. It targets Brazilian mid-market companies (40–100 employees, 3–6 years old) in crisis-resistant niches.

**How to test:**
```bash
curl -X POST http://localhost:8000/config/run \
  -H "Content-Type: application/json" \
  -d @inputs/run_config_example.json
```

---

### 2. Full Mock Run Folder

**Path:** `outputs/run_mock_test/`

This simulates a complete pipeline run with 6 scraped records representing every major scenario:

| # | Company | Domain | Scenario | Outcome |
|---|---|---|---|---|
| 1 | Converta AI | `converta.ai` | HOT lead — full enrichment, CTO contact, positive tech stack | Stored |
| 2 | Saúde Digital BH | `saudedigital.bh` | WARM lead — VP of Engineering, good fit | Stored |
| 3 | AgroTech Campinas | `agrotech.campinas` | COLD lead — small headcount, no contact | Stored |
| 4 | DataCorp Brasil | `datacorp.br` | Has Snowflake + dbt + Airflow, hiring data engineers | Dropped at enrichment |
| 5 | Startup Velha | `startupvelha.com` | Founded 2010, outside year window | Dropped at filtering |
| 6 | LogTech SP | `logtech.sp` | Already in registry (revisit), score improved | Stored (revisit) |

---

### File-by-File Usage

#### `run_config.json`
Written by **config-service**. Contains derived fields (`founded_year_min`, `founded_year_max`).

#### `raw_records.jsonl`
Written by **scraping-service**. Input for enrichment-service.

**Test enrichment-service manually:**
```bash
cd enrichment-service
python -c "from reader import read_raw_records; print(next(read_raw_records('../outputs/run_mock_test')))"
```

#### `enriched_records.jsonl`
Written by **enrichment-service**. Input for filtering-service.

**Test filtering-service manually:**
```bash
cd filtering-service
python -c "from reader import read_enriched_records; print(next(read_enriched_records('../outputs/run_mock_test')))"
```

#### `scored_records.jsonl`
Written by **filtering-service**. Input for dedup-service.

**Test dedup-service manually:**
```bash
cd dedup-service
python -c "from reader import read_scored_records; print(next(read_scored_records('../outputs/run_mock_test')))"
```

#### `deduped_records.jsonl`
Written by **dedup-service**. Input for storage-service.

**Test storage-service manually:**
```bash
cd storage-service
python -c "from reader import read_deduped_records; print(next(read_deduped_records('../outputs/run_mock_test')))"
```

#### `dropped_records.jsonl`
Accumulated across all stages. Each dropped record has `drop_reason` and `drop_stage`.

#### `leads.csv` / `contacts.csv`
Written by **storage-service**. Open directly in Excel or Google Sheets.

#### `summary.json`
Written by **storage-service**. Read by **reporting-service**.

**Test reporting-service manually:**
```bash
cd reporting-service
python -c "from reader import read_summary; print(read_summary('../outputs/run_mock_test'))"
```

---

### Cross-Run Deduplication Registry

**File:** `outputs/dedup_registry.json`

Contains pre-seeded entries for `logtech.sp` so the dedup-service will detect it as a revisit. You can edit `last_seen_at` to test freshness-window behavior:

- Set `last_seen_at` to recent (< 90 days) → record dropped as `duplicate_recent`
- Set `last_seen_at` to old (> 90 days) → record passes as `revisit`

---

## Quick Validation Commands

```bash
# Verify JSONL line counts
echo "Raw: $(wc -l < outputs/run_mock_test/raw_records.jsonl)"
echo "Enriched: $(wc -l < outputs/run_mock_test/enriched_records.jsonl)"
echo "Scored: $(wc -l < outputs/run_mock_test/scored_records.jsonl)"
echo "Deduped: $(wc -l < outputs/run_mock_test/deduped_records.jsonl)"
echo "Dropped: $(wc -l < outputs/run_mock_test/dropped_records.jsonl)"

# Inspect a single record
python -m json.tool <<< $(sed -n '1p' outputs/run_mock_test/enriched_records.jsonl)

# Run all tests
for svc in config-service scraping-service enrichment-service filtering-service dedup-service storage-service; do
  echo "=== $svc ==="
  (cd $svc && python -m pytest tests/ -q)
done
cd reporting-service && python -m pytest ../tests/ -q
```

---

## Extending the Mocks

To add more test cases, edit the Python generation script (or append directly to the `.jsonl` files) and ensure:

1. `run_id` matches `"run_mock_test"` throughout
2. Each record follows the schema documented in `docs/S02_scraping.md` through `docs/S06_storage.md`
3. `dedup_registry.json` is updated if you want cross-run dedup behavior

---

*Generated for pipeline validation — modify freely for your own test scenarios.*
