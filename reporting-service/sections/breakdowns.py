def render_breakdowns(summary: dict) -> str:
    by_niche = summary.get("breakdown_by_niche", {})
    by_city = summary.get("breakdown_by_city", {})

    niche_rows = "\n".join(f"| {niche} | {count} |" for niche, count in by_niche.items())
    niche_table = f"| Niche | Leads |\n|---|---|\n{niche_rows}" if niche_rows else "_No niche data._"

    city_rows = "\n".join(f"| {city} | {count} |" for city, count in by_city.items())
    city_table = f"| City | Leads |\n|---|---|\n{city_rows}" if city_rows else "_No city data._"

    return (
        f"## Breakdown by Niche\n\n{niche_table}\n\n---\n"
        f"## Breakdown by City\n\n{city_table}\n\n---\n"
    )
