from typing import Optional


def classify_tier(final_score: float) -> Optional[str]:
    if final_score >= 0.80:
        return "HOT"
    if final_score >= 0.60:
        return "WARM"
    if final_score >= 0.40:
        return "COLD"
    return None
