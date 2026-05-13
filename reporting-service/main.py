import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

from config import settings
from reader import read_summary, read_top_leads
from sections.header import render_header
from sections.funnel import render_funnel
from sections.tiers import render_tiers
from sections.top_leads import render_top_leads
from sections.improved import render_improved
from sections.breakdowns import render_breakdowns
from sections.quality import render_quality

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title="Reporting Service")


class TriggerPayload(BaseModel):
    run_id: str


@app.post("/report/run", status_code=202)
async def report_run(payload: TriggerPayload):
    asyncio.create_task(_run_pipeline(payload.run_id))
    return {"run_id": payload.run_id, "status": "accepted"}


async def _run_pipeline(run_id: str) -> None:
    run_dir = Path(settings.output_base_path) / run_id

    try:
        summary = read_summary(run_dir)
    except FileNotFoundError:
        logger.error("summary.json missing for run %s — cannot generate report", run_id)
        return

    leads = read_top_leads(run_dir, count=settings.top_leads_count)

    section_fns = [
        ("header", lambda: render_header(summary, run_dir=str(run_dir))),
        ("funnel", lambda: render_funnel(summary)),
        ("tiers", lambda: render_tiers(summary)),
        ("top_leads", lambda: render_top_leads(leads)),
        ("improved", lambda: render_improved(summary, leads)),
        ("breakdowns", lambda: render_breakdowns(summary)),
        ("quality", lambda: render_quality(summary, leads)),
    ]

    parts = []
    for name, fn in section_fns:
        try:
            parts.append(fn())
        except Exception as e:
            logger.warning("Section '%s' failed: %s", name, e)
            parts.append(f"\n> Section '{name}' failed to render: {e}\n\n---\n")

    report_md = "\n".join(parts)
    report_path = run_dir / "report.md"
    report_path.write_text(report_md, encoding="utf-8")

    stored = summary.get("pipeline_counts", {}).get("stored", 0)
    tiers = summary.get("tier_distribution", {})
    hot = tiers.get("HOT", {}).get("count", 0)
    warm = tiers.get("WARM", {}).get("count", 0)
    cold = tiers.get("COLD", {}).get("count", 0)
    top_score = summary.get("score_distribution", {}).get("max", 0)

    print(f"Report written: {report_path.absolute()}")
    print(f"{run_id} — {stored} leads stored ({hot} HOT, {warm} WARM, {cold} COLD) — top score: {top_score}")
