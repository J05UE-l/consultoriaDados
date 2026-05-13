import pytest
from delta import compute_delta, ScoreDirection


def test_upward_delta_above_threshold():
    result = compute_delta(previous=0.70, current=0.87, threshold=0.15)
    assert result.delta == pytest.approx(0.17, abs=1e-4)
    assert result.direction == ScoreDirection.IMPROVED


def test_downward_delta_above_threshold():
    result = compute_delta(previous=0.87, current=0.65, threshold=0.15)
    assert result.direction == ScoreDirection.DECLINED


def test_small_delta_is_stable():
    result = compute_delta(previous=0.70, current=0.72, threshold=0.15)
    assert result.direction == ScoreDirection.STABLE
