import pytest
from hard_filter import apply_hard_filters, HardFilterResult

CONFIG_FILTERS = {
    "headcount_min": 40,
    "headcount_max": 100,
    "founded_year_min": 2019,
    "founded_year_max": 2023,
    "country": "Brazil",
}


def make_record(**overrides):
    base = {
        "company": {
            "headcount_range": "51-100",
            "founded_year": 2020,
            "location": "São Paulo, Brazil",
        },
        "tech_stack": {"data_infrastructure_present": False},
        "job_postings": {"data_engineering_hiring": False},
        "cnpj_verification": {"verified": True, "status": "ATIVA", "opening_year": 2020},
    }
    for k, v in overrides.items():
        base[k] = v
    return base


def test_passing_record_returns_passed():
    result = apply_hard_filters(make_record(), CONFIG_FILTERS, strict=False)
    assert result.passed is True


def test_headcount_out_of_range_fails():
    rec = make_record(company={"headcount_range": "201-500", "founded_year": 2020, "location": "Brazil"})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is False
    assert "headcount" in result.reason


def test_headcount_range_overlap_allowed_in_non_strict():
    # "11-50" overlaps with 40-100
    rec = make_record(company={"headcount_range": "11-50", "founded_year": 2020, "location": "Brazil"})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is True


def test_headcount_must_be_fully_inside_in_strict_mode():
    rec = make_record(company={"headcount_range": "11-50", "founded_year": 2020, "location": "Brazil"})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=True)
    assert result.passed is False


def test_founded_year_out_of_range_fails():
    rec = make_record(
        company={"headcount_range": "51-100", "founded_year": 2010, "location": "Brazil"},
        cnpj_verification={"verified": True, "status": "ATIVA", "opening_year": 2010},
    )
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is False
    assert "founded_year" in result.reason


def test_data_infrastructure_present_fails():
    rec = make_record(tech_stack={"data_infrastructure_present": True})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is False


def test_data_engineering_hiring_fails():
    rec = make_record(job_postings={"data_engineering_hiring": True})
    result = apply_hard_filters(rec, CONFIG_FILTERS, strict=False)
    assert result.passed is False
