from models import JobResults


def update_confidence_score(record: dict, jobs: JobResults) -> float:
    score = float(record.get("confidence_score", 0.0))

    contact = jobs.contact
    if contact.role and ("CTO" in contact.role or "VP" in contact.role):
        score += 0.08 if contact.email else 0.04

    tech = jobs.tech_stack
    if tech.positive_signals_found and not tech.data_infrastructure_present:
        score += 0.10

    cnpj = jobs.cnpj_verification
    if cnpj.verified and cnpj.status == "ATIVA" and cnpj.founding_year_match:
        score += 0.07

    postings = jobs.job_postings
    if not postings.data_engineering_hiring:
        score += 0.10 if postings.data_adjacent_roles > 0 else 0.05

    return min(round(score, 4), 1.0)
