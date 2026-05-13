def render_tiers(summary: dict) -> str:
    tiers = summary.get("tier_distribution", {})
    scores = summary.get("score_distribution", {})

    tier_rows = "\n".join(
        f"| {tier} | {data.get('count', 0)} | {data.get('pct', 0)}% |"
        for tier, data in tiers.items()
    )
    tier_table = f"| Tier | Count | % |\n|---|---|---|\n{tier_rows}"

    score_block = (
        f"**Min:** {scores.get('min', '—')}  "
        f"**Max:** {scores.get('max', '—')}  "
        f"**Mean:** {scores.get('mean', '—')}  "
        f"**Median:** {scores.get('median', '—')}"
    )

    return f"## Tier Distribution\n\n{tier_table}\n\n{score_block}\n\n---\n"
