from scoring.engine import DimensionScores


def generate_evidence(dims: DimensionScores, record: dict, target_niches: list[str]) -> dict[str, str]:
    return {
        "niche_fit": _niche_evidence(record, dims.niche_fit, target_niches),
        "data_infrastructure": _data_infra_evidence(record, dims.data_infrastructure),
        "size_fit": _size_fit_evidence(record, dims.size_fit),
        "seniority": _seniority_evidence(record, dims.seniority),
    }


def _niche_evidence(record: dict, score: float, targets: list[str]) -> str:
    niche = record.get("company", {}).get("niche")
    if not niche:
        return "Niche field is missing."
    if niche.lower() in [t.lower() for t in targets]:
        return f"Company niche '{niche}' is an exact match to the target niche list."
    return f"Company niche '{niche}' is semantically similar to target niches (score {score:.2f})."


def _data_infra_evidence(record: dict, score: float) -> str:
    tech = record.get("tech_stack", {})
    postings = record.get("job_postings", {})
    neg = tech.get("negative_signals_found", [])
    pos = tech.get("positive_signals_found", [])
    de_hiring = postings.get("data_engineering_hiring", False)
    parts = []
    if not neg:
        parts.append("No data infrastructure detected.")
    if pos:
        parts.append(f"Positive signals: {', '.join(pos)}.")
    if not de_hiring:
        parts.append("No data engineering hiring detected.")
    return " ".join(parts) if parts else f"Partial evidence (score {score:.2f})."


def _size_fit_evidence(record: dict, score: float) -> str:
    headcount = record.get("company", {}).get("headcount_range", "unknown")
    return f"Headcount range '{headcount}' (size fit score {score:.2f})."


def _seniority_evidence(record: dict, score: float) -> str:
    contact = record.get("contact", {})
    role = contact.get("role", "unknown")
    email = contact.get("email")
    conf = contact.get("email_confidence")
    if not role or role == "unknown":
        return "No contact found."
    base = f"Contact is {role}."
    if email and conf:
        base += f" Verified email (confidence {conf:.2f})."
    return base
