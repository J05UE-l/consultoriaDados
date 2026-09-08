from tier_classifier import classify_tier


def test_080_to_100_is_hot(): assert classify_tier(0.85) == "HOT"
def test_060_to_079_is_warm(): assert classify_tier(0.70) == "WARM"
def test_040_to_059_is_cold(): assert classify_tier(0.50) == "COLD"
def test_below_040_is_none(): assert classify_tier(0.30) is None
def test_exactly_040_is_cold(): assert classify_tier(0.40) == "COLD"
def test_exactly_060_is_warm(): assert classify_tier(0.60) == "WARM"
def test_exactly_080_is_hot(): assert classify_tier(0.80) == "HOT"
