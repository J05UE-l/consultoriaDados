from scoring.data_infrastructure import score_data_infrastructure


def test_all_positive_returns_1():
    record = {
        "tech_stack": {
            "negative_signals_found": [],
            "positive_signals_found": ["AWS", "Metabase"],
        },
        "job_postings": {
            "data_engineering_hiring": False,
            "data_adjacent_roles": 1,
        },
    }
    assert score_data_infrastructure(record) == 1.0


def test_no_positive_signals_returns_0_70():
    # no neg (+0.50) + no pos (0) + no de hiring (+0.20) + no adjacent (0) = 0.70
    record = {
        "tech_stack": {"negative_signals_found": [], "positive_signals_found": []},
        "job_postings": {"data_engineering_hiring": False, "data_adjacent_roles": 0},
    }
    assert score_data_infrastructure(record) == 0.70


def test_empty_tech_stack_scores_0_70():
    # missing keys treated as falsy: no neg (+0.50) + no de hiring (+0.20) = 0.70
    record = {
        "tech_stack": {},
        "job_postings": {},
    }
    assert score_data_infrastructure(record) == 0.70
