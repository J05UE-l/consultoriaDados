from datetime import datetime, timezone


def is_stale(last_seen_at: str, window_days: int) -> bool:
    if window_days == 0:
        return True
    last_seen = datetime.fromisoformat(last_seen_at.replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    days_since = (now - last_seen).days
    return days_since > window_days
