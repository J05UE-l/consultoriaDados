import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from llm_client import LLMClient
from agent import LLMAgent
from browser import BrowserSession
from normalizer import normalize_record
from guardrails import apply_guardrails
from writer import RecordWriter
from trigger import trigger_enrichment_service, TriggerError
from adapters.crunchbase import CrunchbaseAdapter
from adapters.linkedin import LinkedInAdapter
from adapters.google import GoogleAdapter

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Scraping Service")

_ADAPTER_MAP = {
    "crunchbase": CrunchbaseAdapter,
    "linkedin": LinkedInAdapter,
    "google": GoogleAdapter,
}


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/scrape/run", status_code=202)
async def scrape_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id
    config_path = run_dir / "run_config.json"
    config = json.loads(config_path.read_text())

    writer = RecordWriter(run_dir=run_dir)
    system_prompt = _build_system_prompt(config)
    sources = config["scraping"]["sources"]

    if settings.llm_provider == "ollama":
        base_url = f"http://{settings.ollama_host}:{settings.ollama_port}"
        model = settings.ollama_model
    else:
        base_url = settings.llm_base_url or None
        model = settings.llm_model

    client = LLMClient(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        base_url=base_url,
        model=model,
    )
    agent = LLMAgent(client=client, system_prompt=system_prompt)

    async with BrowserSession(
        obscura_host=settings.obscura_host,
        obscura_port=settings.obscura_port,
    ) as session:
        tasks = [
            _ADAPTER_MAP[src](config=config, agent=agent, session=session).run()
            for src in sources
            if src in _ADAPTER_MAP
        ]
        all_results = await asyncio.gather(*tasks, return_exceptions=True)

    scraped_at = datetime.now(timezone.utc).isoformat()

    for source, results in zip(sources, all_results):
        if isinstance(results, Exception):
            logger.error("Adapter %s failed: %s", source, results)
            continue
        for raw in results:
            confidence = raw.pop("_confidence", 0.5)
            record = normalize_record(
                raw=raw,
                source=source,
                run_id=run_id,
                scraped_at=scraped_at,
                confidence_score=confidence,
            )
            guardrail_result = apply_guardrails(record, config["guardrails"])
            if guardrail_result.passed:
                record.warnings.extend(guardrail_result.warnings)
                writer.write_passed(record)
            else:
                writer.write_dropped(record, drop_reason=guardrail_result.drop_reason)

    try:
        await trigger_enrichment_service(run_id=run_id, url=settings.enrichment_service_url)
    except TriggerError as e:
        logger.error("Failed to trigger enrichment service: %s", e)


def _build_system_prompt(config: dict) -> str:
    ctx = config["llm_context"]
    return (
        f"Objective: {ctx['objective']}\n"
        f"Persona: {ctx['persona']}\n"
        f"Positive signals: {', '.join(ctx['positive_signals'])}\n"
        f"Negative signals: {', '.join(ctx['negative_signals'])}\n"
        "Return a JSON object with company fields and a confidence_score (0.0–1.0)."
    )
