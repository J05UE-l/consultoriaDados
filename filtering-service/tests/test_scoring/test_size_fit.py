from scoring.size_fit import score_size_fit


def test_center_headcount_returns_near_1():
    # window 40-100, center=70; midpoint of 51-100 = 75.5, distance=5.5, half_range=30
    score = score_size_fit("51-100", headcount_min=40, headcount_max=100)
    assert 0.8 <= score <= 1.0


def test_edge_headcount_returns_floor():
    score = score_size_fit("40-50", headcount_min=40, headcount_max=100)
    assert score >= 0.20


def test_unrecognized_range_returns_0_30():
    score = score_size_fit("unknown", headcount_min=40, headcount_max=100)
    assert score == 0.30
