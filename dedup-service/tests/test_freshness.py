from datetime import datetime, timezone, timedelta
from freshness import is_stale


def test_record_seen_200_days_ago_is_stale():
    last_seen = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
    assert is_stale(last_seen, window_days=90) is True


def test_record_seen_10_days_ago_is_not_stale():
    last_seen = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    assert is_stale(last_seen, window_days=90) is False


def test_window_0_means_always_stale():
    last_seen = datetime.now(timezone.utc).isoformat()
    assert is_stale(last_seen, window_days=0) is True


def test_exactly_on_boundary_is_not_stale():
    last_seen = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
    assert is_stale(last_seen, window_days=90) is False
