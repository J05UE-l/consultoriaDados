from datetime import date
from models.config import RunConfig


def derive_fields(config: RunConfig) -> RunConfig:
    current_year = date.today().year
    hard_filters = config.guardrails.hard_filters

    if hard_filters.founded_year_min is None:
        hard_filters.founded_year_min = current_year - config.icp.operation_years.max

    if hard_filters.founded_year_max is None:
        hard_filters.founded_year_max = current_year - config.icp.operation_years.min

    return config
