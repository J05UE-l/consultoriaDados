import json
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def build_summary(
    run_config: dict,
    records: list[dict],
    dropped: list[dict],
    pipeline_counts: dict,
    top_leads_count: int = 10,
) -> dict:
    tiers = {"HOT": 0, "WARM": 0, "COLD": 0}
    scores = []
    new_count = revisit_count = improved = declined = stable = 0
    email_count = cnpj_count = 0
    niche_counts: dict[str, int] = defaultdict(int)
    city_counts: dict[str, int] = defaultdict(int)
    top_leads = []

    for r in records:
        scoring = r.get("scoring", {})
        dedup = r.get("dedup", {})
        company = r.get("company", {})
        contact = r.get("contact", {})
        cnpj = r.get("cnpj_verification", {})

        tier = scoring.get("tier")
        if tier in tiers:
            tiers[tier] += 1

        score = scoring.get("final_score")
        if score is not None:
            scores.append(float(score))

        status = dedup.get("status")
        if status == "new":
            new_count += 1
        elif status == "revisit":
            revisit_count += 1

        direction = dedup.get("score_direction")
        if direction == "score_improved":
            improved += 1
        elif direction == "score_declined":
            declined += 1
        elif direction == "score_stable":
            stable += 1

        if contact.get("email"):
            email_count += 1
        if cnpj.get("verified"):
            cnpj_count += 1

        if company.get("niche"):
            niche_counts[company["niche"]] += 1
        if company.get("hq_city"):
            city_counts[company["hq_city"]] += 1

        top_leads.append({
            "domain": company.get("domain"),
            "company_name": company.get("name"),
            "tier": tier,
            "final_score": score,
            "niche": company.get("niche"),
            "hq_city": company.get("hq_city"),
            "contact_name": contact.get("name"),
            "contact_role": contact.get("role"),
            "contact_email": contact.get("email"),
        })

    top_leads.sort(key=lambda x: float(x.get("final_score") or 0), reverse=True)

    drop_summary: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for d in dropped:
        stage = d.get("drop_stage", "unknown")
        reason = d.get("drop_reason", "unknown")
        drop_summary[f"{stage}_stage"][reason] += 1

    total = len(records)

    return {
        "run_id": run_config["run_id"],
        "label": run_config.get("meta", {}).get("label"),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_counts": pipeline_counts,
        "drop_summary": {k: dict(v) for k, v in drop_summary.items()},
        "tier_distribution": {
            t: {"count": c, "pct": round(c / total * 100, 1) if total else 0}
            for t, c in tiers.items()
        },
        "score_distribution": {
            "min": round(min(scores), 4) if scores else 0,
            "max": round(max(scores), 4) if scores else 0,
            "mean": round(statistics.mean(scores), 4) if scores else 0,
            "median": round(statistics.median(scores), 4) if scores else 0,
        },
        "dedup_summary": {
            "new_companies": new_count,
            "revisited_companies": revisit_count,
            "score_improved": improved,
            "score_declined": declined,
            "score_stable": stable,
        },
        "leads_with_verified_email": email_count,
        "leads_with_cnpj_verified": cnpj_count,
        "breakdown_by_niche": dict(sorted(niche_counts.items(), key=lambda x: x[1], reverse=True)),
        "breakdown_by_city": dict(sorted(city_counts.items(), key=lambda x: x[1], reverse=True)),
        "top_leads": top_leads[:top_leads_count],
    }


def write_summary(summary: dict, run_dir: Path | str) -> None:
    path = Path(run_dir) / "summary.json"
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
