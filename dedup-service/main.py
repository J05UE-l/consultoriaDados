import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from reader import read_scored_records
from registry import DedupRegistry
from normalizer import normalize_domain
from freshness import is_stale
from delta import compute_delta
from writer import DedupWriter
from trigger import trigger_storage_service, TriggerError

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Dedup Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/dedup/run", status_code=202)
async def dedup_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    base_path = Path(settings.output_base_path)

    registry = DedupRegistry(base_path=base_path)
    writer = DedupWriter(run_dir=run_dir)

    for record in read_scored_records(run_dir):
        domain = normalize_domain(record.get("company", {}).get("domain"))
        cnpj = record.get("cnpj_verification", {}).get("cnpj")
        score = record.get("scoring", {}).get("final_score", 0.0)
        tier = record.get("scoring", {}).get("tier", "COLD")
        now = datetime.now(timezone.utc).isoformat()

        entry = registry.lookup_domain(domain) if domain else None

        if entry is None and cnpj:
            cnpj_entry = registry.lookup_cnpj(cnpj)
            if cnpj_entry:
                entry = cnpj_entry
                if domain:
                    registry.update(cnpj_entry["domain"], score=score, tier=tier, run_id=run_id)

        if entry is None:
            if domain:
                registry.register(domain=domain, cnpj=cnpj, score=score, tier=tier, run_id=run_id)
            dedup_block = {
                "status": "new",
                "revisit": False,
                "first_seen_at": now,
                "last_seen_at": None,
                "times_seen": 1,
                "previous_score": None,
                "score_delta": None,
                "score_direction": None,
                "drop_reason": None,
            }
            writer.write_passed(record, dedup_block=dedup_block)
            continue

        stale = is_stale(entry["last_seen_at"], window_days=settings.freshness_window_days)
        if not stale:
            writer.write_dropped(record, drop_reason="duplicate_recent")
            continue

        delta_result = compute_delta(
            previous=entry["last_score"],
            current=score,
            threshold=settings.score_delta_threshold,
        )
        if domain:
            registry.update(domain=domain, score=score, tier=tier, run_id=run_id)

        dedup_block = {
            "status": "revisit",
            "revisit": True,
            "first_seen_at": entry.get("first_seen_at"),
            "last_seen_at": entry.get("last_seen_at"),
            "times_seen": entry.get("times_seen", 1) + 1,
            "previous_score": entry["last_score"],
            "score_delta": delta_result.delta,
            "score_direction": delta_result.direction.value,
            "drop_reason": None,
        }
        writer.write_passed(record, dedup_block=dedup_block)

    registry.save()

    try:
        await trigger_storage_service(run_id=run_id, url=settings.storage_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger storage service: %s", e)
