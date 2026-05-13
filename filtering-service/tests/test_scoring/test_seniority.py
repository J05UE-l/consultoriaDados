from scoring.seniority import score_seniority


def test_cto_with_verified_email_capped_at_1():
    score = score_seniority(role="CTO", email="x@y.com", email_confidence=0.91)
    assert score == 1.0


def test_no_contact_returns_0_10():
    score = score_seniority(role=None, email=None, email_confidence=None)
    assert score == 0.10


def test_vp_engineering_returns_0_90():
    score = score_seniority(role="VP of Engineering", email=None, email_confidence=None)
    assert score == 0.90


def test_tech_lead_returns_0_60():
    score = score_seniority(role="Tech Lead", email=None, email_confidence=None)
    assert score == 0.60
