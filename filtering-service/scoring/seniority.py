from typing import Optional

_ROLE_SCORES: dict[str, float] = {
    "cto": 1.00,
    "vp of engineering": 0.90,
    "head of engineering": 0.80,
    "co-founder": 0.75,
    "tech lead": 0.60,
    "co-founder (non-technical)": 0.40,
}
_DEFAULT_ENG_SCORE = 0.30
_NO_CONTACT_SCORE = 0.10
_EMAIL_BONUS = 0.05
_EMAIL_BONUS_THRESHOLD = 0.85


def score_seniority(
    role: Optional[str],
    email: Optional[str],
    email_confidence: Optional[float],
) -> float:
    if not role:
        return _NO_CONTACT_SCORE

    role_lower = role.lower()
    base = _DEFAULT_ENG_SCORE
    for key, value in _ROLE_SCORES.items():
        if key in role_lower:
            base = value
            break

    if email and email_confidence and email_confidence >= _EMAIL_BONUS_THRESHOLD:
        base = min(base + _EMAIL_BONUS, 1.0)

    return round(base, 4)
