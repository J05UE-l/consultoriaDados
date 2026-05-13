from dataclasses import dataclass, field
from models import RawRecord


@dataclass
class GuardrailResult:
    passed: bool
    drop_reason: str | None = None
    warnings: list[str] = field(default_factory=list)


_FIELD_PATH = {
    "name": lambda r: r.company.name,
    "domain": lambda r: r.company.domain,
    "founded_year": lambda r: r.company.founded_year,
    "headcount_range": lambda r: r.company.headcount_range,
    "linkedin_url": lambda r: r.company.linkedin_url,
    "niche": lambda r: r.company.niche,
    "contact_name": lambda r: r.contact.name,
    "contact_role": lambda r: r.contact.role,
}


def apply_guardrails(record: RawRecord, config: dict) -> GuardrailResult:
    warnings: list[str] = []

    if record.confidence_score < config["min_confidence_score"]:
        return GuardrailResult(
            passed=False,
            drop_reason=f"confidence_score {record.confidence_score} below threshold {config['min_confidence_score']}",
        )

    for field_name in config.get("reject_if_missing", []):
        getter = _FIELD_PATH.get(field_name)
        value = getter(record) if getter else None
        if value is None:
            return GuardrailResult(
                passed=False,
                drop_reason=f"required field missing: {field_name}",
            )

    if config.get("require_verifiable_founding_date") and record.company.founded_year is not None:
        accepted = config.get("founding_date_accepted_sources", [])
        if record.company.founded_year_source not in accepted:
            return GuardrailResult(
                passed=False,
                drop_reason=f"founding_year_source '{record.company.founded_year_source}' not in accepted sources",
            )

    if config.get("require_linkedin_presence") and not record.company.linkedin_url:
        return GuardrailResult(
            passed=False,
            drop_reason="linkedin_url missing and require_linkedin_presence is true",
        )

    for field_name in config.get("flag_if_missing", []):
        getter = _FIELD_PATH.get(field_name)
        value = getter(record) if getter else None
        if value is None:
            warnings.append(f"optional field missing: {field_name}")

    return GuardrailResult(passed=True, warnings=warnings)
