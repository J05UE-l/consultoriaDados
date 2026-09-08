import pytest
import copy
from models.config import RunConfig
from models.validators import validate_business_rules, ValidationError as BizError
from tests.test_models import VALID_PAYLOAD


def test_scoring_weights_sum_to_one():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["llm_context"]["scoring_weights"]["niche_fit"] = 0.99
    config = RunConfig(**payload)
    with pytest.raises(BizError, match="scoring_weights must sum to 1.0"):
        validate_business_rules(config)


def test_operation_years_min_lt_max():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["icp"]["operation_years"]["min"] = 6
    payload["icp"]["operation_years"]["max"] = 3
    config = RunConfig(**payload)
    with pytest.raises(BizError, match="operation_years.min must be less than max"):
        validate_business_rules(config)


def test_headcount_min_lt_max():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["icp"]["company_size"]["headcount_min"] = 100
    payload["icp"]["company_size"]["headcount_max"] = 40
    config = RunConfig(**payload)
    with pytest.raises(BizError, match="headcount_min must be less than headcount_max"):
        validate_business_rules(config)


def test_reject_if_missing_subset_of_required_fields():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["guardrails"]["reject_if_missing"] = ["company_name", "domain", "mystery_field"]
    config = RunConfig(**payload)
    with pytest.raises(BizError, match="reject_if_missing"):
        validate_business_rules(config)


def test_positive_signals_min_three():
    payload = copy.deepcopy(VALID_PAYLOAD)
    payload["llm_context"]["positive_signals"] = ["sig1", "sig2"]
    with pytest.raises(Exception):
        RunConfig(**payload)


def test_valid_config_passes_all_rules():
    config = RunConfig(**VALID_PAYLOAD)
    validate_business_rules(config)  # should not raise
