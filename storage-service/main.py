import asyncio
import json
import logging
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from reader import read_deduped_records, read_dropped_records
from flattener import flatten_record
from leads_writer import write_leads_csv
from contacts_writer import write_contacts_csv
from summarizer import build_summary, write_summary
from trigger import trigger_reporting_service, TriggerError

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Storage Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/store/run", status_code=202)
async def store_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config = json.loads((run_dir / "run_config.json").read_text())

    records = list(read_deduped_records(run_dir))
    dropped = list(read_dropped_records(run_dir))

    flat_rows = [flatten_record(r) for r in records]

    write_leads_csv(flat_rows, run_dir=run_dir)
    write_contacts_csv(flat_rows, run_dir=run_dir)

    pipeline_counts = {
        "scraped": _count_stage(dropped, "scraping") + len(records),
        "enriched": len(records) + _count_stage(dropped, "enrichment"),
        "scored": len(records) + _count_stage(dropped, "filtering"),
        "deduped": len(records) + _count_stage(dropped, "deduplication"),
        "stored": len(records),
    }

    summary = build_summary(
        run_config=config,
        records=records,
        dropped=dropped,
        pipeline_counts=pipeline_counts,
        top_leads_count=settings.top_leads_count,
    )
    write_summary(summary, run_dir=run_dir)

    try:
        await trigger_reporting_service(run_id=run_id, url=settings.reporting_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger reporting service: %s", e)


def _count_stage(dropped: list[dict], stage: str) -> int:
    return sum(1 for d in dropped if d.get("drop_stage") == stage)
