def render_top_leads(leads: list[dict]) -> str:
    if not leads:
        return "## Top Leads\n\n_No leads available._\n\n---\n"

    headers = "| Company | Tier | Score | Niche | City | Headcount | Contact | Role | Email | LinkedIn |"
    separator = "|---|---|---|---|---|---|---|---|---|---|"

    rows = []
    for lead in leads:
        rows.append(
            f"| {lead.get('company_name', '')} "
            f"| {lead.get('tier', '')} "
            f"| {lead.get('final_score', '')} "
            f"| {lead.get('niche', '')} "
            f"| {lead.get('hq_city', '')} "
            f"| {lead.get('headcount_range', '')} "
            f"| {lead.get('contact_name', '')} "
            f"| {lead.get('contact_role', '')} "
            f"| {lead.get('contact_email', '')} "
            f"| {lead.get('linkedin_url', '')} |"
        )

    table = "\n".join([headers, separator] + rows)
    return f"## Top Leads\n\n{table}\n\n---\n"
