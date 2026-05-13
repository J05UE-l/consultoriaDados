import asyncio
import json
import logging
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from reader import read_raw_records
from merger import merge_results
from scorer_update import update_confidence_score
from disqualifier import check_disqualifiers
from writer import EnrichmentWriter
from trigger import trigger_filtering_service, TriggerError
from models import JobResults, ContactResult, TechStackResult, CNPJResult, JobPostingsResult
from jobs.contact_resolution import ContactResolutionJob
from jobs.tech_stack import TechStackJob
from jobs.cnpj import CNPJJob
from jobs.job_postings import JobPostingsJob
from clients.apollo import ApolloClient
from clients.hunter import HunterClient
from clients.receita_federal import ReceitaFederalClient
from clients.gupy import GupyClient

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Enrichment Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/enrich/run", status_code=202)
async def enrich_run(payload: TriggerPayload) -> dict:
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config = json.loads((run_dir / "run_config.json").read_text())

    writer = EnrichmentWriter(run_dir=run_dir)
    apollo = ApolloClient(api_key=settings.apollo_api_key)
    hunter = HunterClient(api_key=settings.hunter_api_key)
    receita = ReceitaFederalClient()
    gupy = GupyClient()

    contact_job = ContactResolutionJob(apollo=apollo, hunter=hunter, session=None)
    tech_job = TechStackJob(wappalyzer=None, builtwith=None)
    cnpj_job = CNPJJob(receita_federal_client=receita)
    postings_job = JobPostingsJob(gupy_client=gupy)

    for record in read_raw_records(run_dir):
        try:
            contact_r, tech_r, cnpj_r, postings_r = await asyncio.wait_for(
                asyncio.gather(
                    contact_job.run(record, config),
                    tech_job.run(record, config),
                    cnpj_job.run(record, config),
                    postings_job.run(record, config),
                    return_exceptions=True,
                ),
                timeout=settings.job_timeout_seconds * 4,
            )
        except asyncio.TimeoutError:
            logger.warning("Enrichment timeout for %s", record.get("company", {}).get("domain"))
            writer.write_enriched(record)
            continue

        jobs = JobResults(
            contact=contact_r if isinstance(contact_r, ContactResult) else ContactResult(),
            tech_stack=tech_r if isinstance(tech_r, TechStackResult) else TechStackResult(),
            cnpj_verification=cnpj_r if isinstance(cnpj_r, CNPJResult) else CNPJResult(),
            job_postings=postings_r if isinstance(postings_r, JobPostingsResult) else JobPostingsResult(),
        )

        drop_reason = check_disqualifiers(jobs)
        if drop_reason:
            writer.write_dropped(record, drop_reason=drop_reason)
            continue

        merged = merge_results(record, jobs)
        merged["confidence_score"] = update_confidence_score(merged, jobs)
        writer.write_enriched(merged)

    try:
        await trigger_filtering_service(run_id=run_id, url=settings.filtering_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger filtering service: %s", e)
