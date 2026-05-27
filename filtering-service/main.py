import asyncio
import json
import logging
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from llm_client import LLMClient
from reader import read_enriched_records
from hard_filter import apply_hard_filters
from scoring.engine import compute_final_score
from tier_classifier import classify_tier
from evidence import generate_evidence
from writer import ScoringWriter
from trigger import trigger_dedup_service, TriggerError

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Filtering & Scoring Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/filter/run", status_code=202)
async def filter_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config = json.loads((run_dir / "run_config.json").read_text())

    hard_filters = config["guardrails"]["hard_filters"]
    weights = config["llm_context"]["scoring_weights"]
    icp = config["icp"]
    if settings.llm_provider == "ollama":
        llm_base_url = f"http://{settings.ollama_host}:{settings.ollama_port}"
        llm_model = settings.ollama_model
    else:
        llm_base_url = settings.llm_base_url or None
        llm_model = settings.llm_model

    client = LLMClient(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        base_url=llm_base_url,
        model=llm_model,
    )

    writer = ScoringWriter(run_dir=run_dir)

    for record in read_enriched_records(run_dir):
        filter_result = apply_hard_filters(
            record, hard_filters, strict=settings.headcount_overlap_strict
        )
        if not filter_result.passed:
            writer.write_dropped(record, drop_reason=filter_result.reason)
            continue

        try:
            scoring_result = await compute_final_score(
                record, icp, weights, client
            )
        except Exception as e:
            logger.error("Scoring failed for record: %s", e)
            continue

        tier = classify_tier(scoring_result.final_score)
        if tier is None:
            writer.write_dropped(record, drop_reason="score_below_threshold")
            continue

        ev = generate_evidence(scoring_result.dimensions, record, icp.get("niches", []))
        dims_dict = {
            "niche_fit": {
                "score": scoring_result.dimensions.niche_fit,
                "weight": weights["niche_fit"],
                "contribution": round(scoring_result.dimensions.niche_fit * weights["niche_fit"], 4),
                "evidence": ev["niche_fit"],
            },
            "absence_of_data_infrastructure": {
                "score": scoring_result.dimensions.data_infrastructure,
                "weight": weights["absence_of_data_infrastructure"],
                "contribution": round(scoring_result.dimensions.data_infrastructure * weights["absence_of_data_infrastructure"], 4),
                "evidence": ev["data_infrastructure"],
            },
            "size_fit": {
                "score": scoring_result.dimensions.size_fit,
                "weight": weights["size_fit"],
                "contribution": round(scoring_result.dimensions.size_fit * weights["size_fit"], 4),
                "evidence": ev["size_fit"],
            },
            "seniority_of_contact": {
                "score": scoring_result.dimensions.seniority,
                "weight": weights["seniority_of_contact"],
                "contribution": round(scoring_result.dimensions.seniority * weights["seniority_of_contact"], 4),
                "evidence": ev["seniority"],
            },
        }
        record["scoring"] = {
            "final_score": scoring_result.final_score,
            "tier": tier,
            "hard_filter_passed": True,
            "drop_reason": None,
            "dimensions": dims_dict,
        }
        writer.write_scored(record)

    try:
        await trigger_dedup_service(run_id=run_id, url=settings.dedup_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger dedup service: %s", e)
