from dataclasses import dataclass
from enum import Enum


class ScoreDirection(str, Enum):
    IMPROVED = "score_improved"
    DECLINED = "score_declined"
    STABLE = "score_stable"


@dataclass
class DeltaResult:
    delta: float
    direction: ScoreDirection


def compute_delta(previous: float, current: float, threshold: float) -> DeltaResult:
    delta = round(current - previous, 4)
    abs_delta = abs(delta)

    if abs_delta < threshold:
        return DeltaResult(delta=abs_delta, direction=ScoreDirection.STABLE)

    direction = ScoreDirection.IMPROVED if delta > 0 else ScoreDirection.DECLINED
    return DeltaResult(delta=abs_delta, direction=direction)
