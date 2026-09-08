def score_data_infrastructure(record: dict) -> float:
    tech = record.get("tech_stack", {})
    postings = record.get("job_postings", {})

    score = 0.0

    if not tech.get("negative_signals_found"):
        score += 0.50

    if tech.get("positive_signals_found"):
        score += 0.20

    if not postings.get("data_engineering_hiring", False):
        score += 0.20

    if postings.get("data_adjacent_roles", 0) > 0:
        score += 0.10

    return min(round(score, 4), 1.0)
