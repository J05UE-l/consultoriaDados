def render_header(summary: dict, run_dir: str) -> str:
    return f"""# Run Report — {summary.get("run_id", "unknown")}

**Label:** {summary.get("label", "—")}
**Completed:** {summary.get("completed_at", "—")}
**Leads file:** `{run_dir}/leads.csv`
**Contacts file:** `{run_dir}/contacts.csv`

---
"""
