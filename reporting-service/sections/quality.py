def render_quality(summary: dict, leads: list[dict]) -> str:
    stored = summary.get("pipeline_counts", {}).get("stored", 0) or len(leads)
    email_count = summary.get("leads_with_verified_email", 0)
    cnpj_count = summary.get("leads_with_cnpj_verified", 0)
    contact_count = sum(1 for l in leads if l.get("contact_name"))
    linkedin_count = sum(1 for l in leads if l.get("linkedin_url"))
    tech_count = sum(1 for l in leads if l.get("tech_stack_detected"))

    def pct(n):
        return f"{round(n / stored * 100, 1)}%" if stored else "—"

    rows = [
        f"| Verified email | {email_count} | {pct(email_count)} |",
        f"| CNPJ verified | {cnpj_count} | {pct(cnpj_count)} |",
        f"| Contact found | {contact_count} | {pct(contact_count)} |",
        f"| LinkedIn URL | {linkedin_count} | {pct(linkedin_count)} |",
        f"| Tech stack data | {tech_count} | {pct(tech_count)} |",
    ]

    table = "| Metric | Count | % |\n|---|---|---|\n" + "\n".join(rows)
    return f"## Enrichment Quality\n\n{table}\n\n---\n"
