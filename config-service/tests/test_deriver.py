import copy
from datetime import date
from models.config import RunConfig
from deriver import derive_fields
from tests.test_models import VALID_PAYLOAD


def test_derives_founded_year_min_from_operation_years_max():
    config = RunConfig(**VALID_PAYLOAD)
    current_year = date.today().year
    result = derive_fields(config)
    expected_min = current_year - config.icp.operation_years.max
    assert result.guardrails.hard_filters.founded_year_min == expected_min


def test_derives_founded_year_max_from_operation_years_min():
    config = RunConfig(**VALID_PAYLOAD)
    current_year = date.today().year
    result = derive_fields(config)
    expected_max = current_year - config.icp.operation_years.min
    assert result.guardrails.hard_filters.founded_year_max == expected_max


def test_explicit_founded_year_min_not_overridden():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["guardrails"]["hard_filters"]["founded_year_min"] = 2010
    config = RunConfig(**payload)
    result = derive_fields(config)
    assert result.guardrails.hard_filters.founded_year_min == 2010


def test_explicit_founded_year_max_not_overridden():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["guardrails"]["hard_filters"]["founded_year_max"] = 2023
    config = RunConfig(**payload)
    result = derive_fields(config)
    assert result.guardrails.hard_filters.founded_year_max == 2023
