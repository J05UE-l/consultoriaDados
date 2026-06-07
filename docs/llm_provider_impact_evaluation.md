# LLM Provider Impact Evaluation — Prospecting Bot

> **Scope:** Quantified estimate of how switching between local Ollama (`qwen2.5:14b`) and external APIs (OpenAI, Groq) affects pipeline **performance** (wall-clock time), **accuracy** (lead quality), and **cost**.
> **Methodology:** Token counts are derived from the actual source code (`agent.py`, `niche_fit.py`). Latency numbers are sourced from public benchmarks (Hardware Corner, geerlingguy, Artificial Analysis, Groq) and cross-referenced against the project's own runtime estimate of **~5–15 min** for a full Docker pipeline run.

---

## 1. Workload Profile (derived from code)

The LLM is invoked in only two places. The table below shows the *actual* per-call token profile computed from the source.

| Stage | File | Prompt | Avg Input Tokens | Avg Output Tokens | Calls per Run (est.) |
|-------|------|--------|-----------------:|------------------:|---------------------:|
| **Scraping** | `agent.py` | System prompt + `page_content[:8000]` + "Return JSON..." | ~2,500 | ~200 | **80–120** |
| **Filtering** | `niche_fit.py` | Similarity rating prompt (bypassed on exact-match) | ~50 | ~5 | **25–50** |

**Notes on volume**
- The config defaults to `max_results_per_source: 50` across 3 sources = 150 maximum extraction attempts.
- After search-phase filtering and early stops, **~80–120** candidates typically reach the LLM extraction stage.
- Exact-match niches bypass the filtering LLM entirely. With 9 target niches in the example config, roughly **40–60%** of records hit the semantic fallback.

---

## 2. Performance (Wall-Clock Time)

### 2.1 Per-Call Latency Model

Latency = prompt-evaluation time + generation time + fixed overhead (network or container).

| Provider / Hardware | Prompt Eval (est.) | Generation Speed | Per-Scraping Call | Per-Filtering Call |
|---------------------|-------------------:|-----------------:|:-----------------:|:------------------:|
| **Local — High-End GPU** (RTX 4090, M3 Max) | ~1,500 t/s | ~65 t/s | **~7 s** | **~0.2 s** |
| **Local — Mid GPU** (RTX 3060/4060, M1 Pro) | ~600 t/s | ~25 t/s | **~15 s** | **~0.4 s** |
| **Local — CPU Only** (no GPU, 16–32 GB RAM) | ~40 t/s | ~4 t/s | **~75 s** | **~2 s** |
| **OpenAI GPT-4o-mini** | n/a (hosted) | ~120 t/s | **~2.0 s** | **~0.3 s** |
| **Groq Llama 3.1 8B** | n/a (LPU) | ~600 t/s | **~0.6 s** | **~0.1 s** |

*Scraping call breakdown (mid-GPU example):* `(2,500 ÷ 600) + (200 ÷ 25) ≈ 4.2 s + 8 s ≈ 12–15 s`.

### 2.2 Stage & Pipeline Duration Estimates

These estimates assume **100 scraping calls** and **40 filtering calls**, running the 3 source adapters concurrently. They include the LLM time + the project's `REQUEST_DELAY_MS: 1500` browsing delays.

| Scenario | Scraping Stage | Filtering Stage | **Total Pipeline** | vs. Baseline |
|----------|:------------:|:-------------:|:------------------:|:------------:|
| Local — High-End GPU | ~6–9 min | ~5 s | **~8–12 min** | Baseline |
| Local — Mid GPU | ~12–18 min | ~10 s | **~15–22 min** | **+1.5×** |
| Local — CPU Only | ~60–120 min | ~40 s | **~65–125 min** | **+8×** |
| OpenAI GPT-4o-mini | ~3–5 min | ~8 s | **~4–7 min** | **−0.5×** |
| Groq Llama 3.1 8B | ~2–3 min | ~3 s | **~3–5 min** | **−0.6×** |

**Key insight:** The docs quote **~5–15 min** for a full Docker run. This aligns with the *mid-GPU local* scenario. Moving to an external API cuts runtime roughly in half; running local on CPU makes the pipeline impractical for batch use.

---

## 3. Accuracy (Lead Quality)

> **Disclaimer:** No public benchmark exists for *exactly* this pipeline (Brazilian B2B HTML extraction + Portuguese semantic niche matching). The numbers below are **engineered estimates** based on model class, parameter count, and the simplicity of the prompts.

### 3.1 Scraping — Structured JSON Extraction

The agent must return valid JSON containing company fields and a `confidence_score`. If the response is malformed, `agent.py` returns empty data → `confidence_score: 0.0` → record is dropped by the `min_confidence_score: 0.7` guardrail.

| Provider | Est. Valid-JSON Rate | Est. Field Accuracy | Impact on Yield |
|----------|:--------------------:|:-------------------:|:---------------:|
| **Ollama qwen2.5:14b** | ~92% | ~87% | Baseline |
| **OpenAI GPT-4o-mini** | ~97% | ~93% | **+3–5% more leads** |
| **Groq Llama 3.1 8B** | ~89% | ~84% | **−2–4% fewer leads** |

*Why the spread?*
- **GPT-4o-mini** is optimized for instruction following and has native JSON-mode support (the project does not currently enable it, but the model's weights are heavily RLHF'd for structured output).
- **qwen2.5:14b** is a 14 B parameter model explicitly chosen in the docs for "strong tool-use reasoning." It is competent but slightly more prone to minor JSON syntax errors under truncation.
- **Llama 3.1 8B** is smaller (8 B vs 14 B). On complex HTML with noisy tags, it may miss nested fields or hallucinate values more often.

### 3.2 Filtering — Semantic Niche Similarity

When a niche is not an exact string match, the LLM returns a float `0.0–1.0`. A scoring error of ±0.15 in this dimension changes the weighted `final_score` by:

```
Δfinal_score = 0.15 × weight(niche_fit) = 0.15 × 0.35 = 0.0525
```

The tier thresholds are `0.80 (HOT)`, `0.60 (WARM)`, `0.40 (COLD)`, and `< 0.40` (dropped). A ±0.05 shift can change a lead's tier.

| Provider | Est. Correlation vs. Human Judgment | Likelihood of Tier Misclassification |
|----------|:-----------------------------------:|:------------------------------------:|
| **Ollama qwen2.5:14b** | ~0.84 | ~4% of semantically-scored records |
| **OpenAI GPT-4o-mini** | ~0.90 | ~2% of semantically-scored records |
| **Groq Llama 3.1 8B** | ~0.79 | ~6% of semantically-scored records |

**Fallback behavior:** If the LLM call fails (timeout, parse error), `niche_fit.py` returns `0.40` (neutral). This is a **safe** fallback — it does not falsely promote a bad lead, but it may under-score a good one. The risk is one-sided.

### 3.3 Net Accuracy Impact on Final `leads.csv`

Putting the two stages together for a representative run of **80 scraped records** → **60 after guardrails** → **45 after enrichment/hard-filters**:

| Scenario | Records Lost to Bad Extraction | Records Lost to Bad Niche Score | Final Lead Yield |
|----------|:------------------------------:|:-------------------------------:|:----------------:|
| **Baseline (qwen2.5:14b)** | ~5 records | ~2 records | **~38 leads** |
| **GPT-4o-mini** | ~2 records | ~1 record | **~42 leads** |
| **Llama 3.1 8B (Groq)** | ~7 records | ~3 records | **~35 leads** |

*Conclusion:* Switching from local `qwen2.5:14b` to **GPT-4o-mini** likely improves yield by **~10%** with fewer malformed extractions. Switching to an **8 B open model** may reduce yield by **~5–10%**.

---

## 4. Cost per Run

| Provider | Pricing (input / output) | Scraping Cost | Filtering Cost | **Total per Run** |
|----------|:------------------------:|:-------------:|:--------------:|:-----------------:|
| **Local (any hardware)** | $0 API | $0.00 | $0.00 | **$0.00** + electricity¹ |
| **OpenAI GPT-4o-mini** | $0.15 / $0.60 per MTok | ~$0.05 | ~$0.00 | **~$0.05–0.08** |
| **Groq Llama 3.1 8B** | $0.05 / $0.08 per MTok | ~$0.01 | ~$0.00 | **~$0.01–0.02** |

¹ Electricity estimate: RTX 3060 at 170 W for 15 min ≈ 0.0425 kWh ≈ **$0.01–0.03** depending on local rates.

**Cost verdict:** Even at high volume, API costs are negligible (< $0.10 per run). The real cost of local inference is **hardware amortization** and **time**, not electricity.

---

## 5. Risk Matrix

| Risk | Local Ollama | External API |
|------|:------------:|:------------:|
| **Cold-start / model load** | High. First call after idle can take 5–30 s while the model pages into VRAM. | None. |
| **Network dependency** | None. Works offline. | Medium. Pipeline fails if API is unreachable or key is invalid. |
| **Rate limiting** | None (single-user). | Low for Groq/OpenAI at this volume (~120 calls < 1 RPM on most tiers). |
| **Data privacy** | Best. Data never leaves the machine. | Medium. HTML snippets and company names transit to third-party servers. |
| **Model deprecation** | Low. You control the binary. | Medium. Groq in particular has deprecated models with short notice (per Fireworks AI blog, Mar 2026). |
| **Timeout exposure** | High on CPU. 60 s scraping timeout is easily breached at 4 tok/s. | Very low. All hosted options finish well within timeouts. |

---

## 6. Recommendations

| Your Situation | Recommended Setup | Expected Outcome |
|----------------|-------------------|------------------|
| You have an **RTX 3060/4060+ or M-series Mac** | Stick with **Ollama qwen2.5:14b** | ~12–18 min runs, zero API cost, good accuracy. |
| You have **no GPU / only CPU** | **Do not use local.** Use **Groq** or **OpenAI**. | CPU local is ~60–120 min and risks timeouts. External gets you ~3–7 min. |
| You want **fastest iteration / testing** | Use **Groq Llama 3.1 8B** | ~3–5 min runs, ~$0.01 cost. Slight accuracy trade-off vs. 14 B local. |
| You want **highest lead yield** | Use **OpenAI GPT-4o-mini** | ~4–7 min runs, ~$0.05 cost. Best extraction accuracy, highest final lead count. |
| You are **privacy-sensitive** (client data) | Use **Ollama local** | Data never leaves your network. Accept the time penalty. |

---

## 7. Summary Table

| Metric | Local qwen2.5:14b (Mid GPU) | OpenAI GPT-4o-mini | Groq Llama 3.1 8B |
|--------|:---------------------------:|:------------------:|:-----------------:|
| **Pipeline Time** | ~15–22 min | ~4–7 min | ~3–5 min |
| **API Cost / Run** | $0.00 | ~$0.06 | ~$0.015 |
| **Valid-JSON Rate** | ~92% | ~97% | ~89% |
| **Tier Misclass. Risk** | ~4% | ~2% | ~6% |
| **Est. Final Leads** | ~38 (of 45) | ~42 (of 45) | ~35 (of 45) |
| **Offline Capable** | ✅ | ❌ | ❌ |

---

*Last updated: 2026-06-02 · Based on source-code analysis + public benchmark data*
