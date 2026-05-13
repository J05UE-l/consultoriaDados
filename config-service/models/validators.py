from models.config import RunConfig


class ValidationError(Exception):
    pass


def validate_business_rules(config: RunConfig) -> None:
    _check_scoring_weights(config)
    _check_operation_years(config)
    _check_headcount(config)
    _check_reject_subset(config)


def _check_scoring_weights(config: RunConfig) -> None:
    weights = config.llm_context.scoring_weights
    total = round(
        weights.niche_fit
        + weights.absence_of_data_infrastructure
        + weights.size_fit
        + weights.seniority_of_contact,
        10,
    )
    if abs(total - 1.0) > 1e-9:
        raise ValidationError(f"scoring_weights must sum to 1.0, got {total}")


def _check_operation_years(config: RunConfig) -> None:
    years = config.icp.operation_years
    if years.min >= years.max:
        raise ValidationError(
            f"operation_years.min must be less than max, got min={years.min} max={years.max}"
        )


def _check_headcount(config: RunConfig) -> None:
    size = config.icp.company_size
    if size.headcount_min >= size.headcount_max:
        raise ValidationError(
            f"headcount_min must be less than headcount_max, got {size.headcount_min} >= {size.headcount_max}"
        )


def _check_reject_subset(config: RunConfig) -> None:
    required = set(config.scraping.required_fields)
    reject = set(config.guardrails.reject_if_missing)
    diff = reject - required
    if diff:
        raise ValidationError(
            f"reject_if_missing contains fields not in required_fields: {diff}"
        )
