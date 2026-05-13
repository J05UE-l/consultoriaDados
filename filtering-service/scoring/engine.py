import asyncio
from dataclasses import dataclass
from scoring.niche_fit import score_niche_fit
from scoring.data_infrastructure import score_data_infrastructure
from scoring.size_fit import score_size_fit
from scoring.seniority import score_seniority


@dataclass
class DimensionScores:
    niche_fit: float
    data_infrastructure: float
    size_fit: float
    seniority: float


@dataclass
class ScoringResult:
    final_score: float
    dimensions: DimensionScores


async def compute_final_score(
    record: dict,
    icp: dict,
    weights: dict,
    ollama_url: str,
    ollama_model: str,
) -> ScoringResult:
    company = record.get("company", {})
    contact = record.get("contact", {})

    niche_coro = score_niche_fit(
        niche=company.get("niche"),
        target_niches=icp.get("niches", []),
        ollama_url=ollama_url,
        model=ollama_model,
    )
    data_infra_coro = asyncio.to_thread(score_data_infrastructure, record)
    size_coro = asyncio.to_thread(
        score_size_fit,
        company.get("headcount_range"),
        icp["company_size"]["headcount_min"],
        icp["company_size"]["headcount_max"],
    )
    seniority_coro = asyncio.to_thread(
        score_seniority,
        contact.get("role"),
        contact.get("email"),
        contact.get("email_confidence"),
    )

    niche_score, data_infra_score, size_score, seniority_score = await asyncio.gather(
        niche_coro, data_infra_coro, size_coro, seniority_coro
    )

    dims = DimensionScores(
        niche_fit=niche_score,
        data_infrastructure=data_infra_score,
        size_fit=size_score,
        seniority=seniority_score,
    )

    final = round(
        dims.niche_fit * weights["niche_fit"]
        + dims.data_infrastructure * weights["absence_of_data_infrastructure"]
        + dims.size_fit * weights["size_fit"]
        + dims.seniority * weights["seniority_of_contact"],
        4,
    )

    return ScoringResult(final_score=final, dimensions=dims)
