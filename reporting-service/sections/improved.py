def render_improved(summary: dict, leads: list[dict]) -> str:
    count = summary.get("dedup_summary", {}).get("score_improved", 0)
    if count == 0:
        return ""

    improved = [l for l in leads if l.get("score_direction") == "score_improved"]
    if not improved:
        return ""

    headers = "| Company | Prev Score | New Score | Delta | Tier | Contact | Role |"
    separator = "|---|---|---|---|---|---|---|"
    rows = []
    for lead in improved:
        rows.append(
            f"| {lead.get('company_name', '')} "
            f"| {lead.get('previous_score', '—')} "
            f"| {lead.get('final_score', '')} "
            f"| {lead.get('score_delta', '—')} "
            f"| {lead.get('tier', '')} "
            f"| {lead.get('contact_name', '')} "
            f"| {lead.get('contact_role', '')} |"
        )

    table = "\n".join([headers, separator] + rows)
    return (
        f"## Score-Improved Leads\n\n"
        f"These {len(improved)} companies scored significantly higher than in their previous run.\n\n"
        f"{table}\n\n---\n"
    )
