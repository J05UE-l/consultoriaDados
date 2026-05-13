from typing import Optional


def score_size_fit(
    headcount_range: Optional[str],
    headcount_min: int,
    headcount_max: int,
) -> float:
    if not headcount_range:
        return 0.30

    try:
        parts = headcount_range.replace("+", f"-{headcount_max}").split("-")
        low, high = int(parts[0]), int(parts[1])
        estimated = (low + high) / 2
    except (ValueError, IndexError):
        return 0.30

    center = (headcount_min + headcount_max) / 2
    half_range = (headcount_max - headcount_min) / 2

    raw = 1.0 - (abs(estimated - center) / half_range)
    return max(round(raw, 4), 0.20)
