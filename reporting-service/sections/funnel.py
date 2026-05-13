def render_funnel(summary: dict) -> str:
    counts = summary.get("pipeline_counts", {})
    stages = ["scraped", "enriched", "scored", "deduped", "stored"]

    rows = []
    for i, stage in enumerate(stages):
        count_in = counts.get(stages[i - 1], "—") if i > 0 else "—"
        count_out = counts.get(stage, "—")
        dropped = (counts.get(stages[i - 1], 0) - counts.get(stage, 0)) if i > 0 else "—"
        rows.append(f"| {stage.capitalize()} | {count_in} | {dropped} | {count_out} |")

    table = "\n".join([
        "| Stage | In | Dropped | Out |",
        "|---|---|---|---|",
    ] + rows)

    drop_summary = summary.get("drop_summary", {})
    drop_rows = []
    for stage, reasons in drop_summary.items():
        for reason, count in reasons.items():
            drop_rows.append(f"| {stage} | {reason} | {count} |")

    drop_table = ""
    if drop_rows:
        drop_table = "\n\n**Drop reasons:**\n\n| Stage | Reason | Count |\n|---|---|---|\n" + "\n".join(drop_rows)

    return f"## Pipeline Funnel\n\n{table}{drop_table}\n\n---\n"
