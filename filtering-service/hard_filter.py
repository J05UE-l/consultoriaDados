from dataclasses import dataclass
from typing import Optional


@dataclass
class HardFilterResult:
    passed: bool
    reason: Optional[str] = None


def apply_hard_filters(record: dict, filters: dict, strict: bool = False) -> HardFilterResult:
    company = record.get("company", {})
    tech = record.get("tech_stack", {})
    postings = record.get("job_postings", {})
    cnpj = record.get("cnpj_verification", {})

    if tech.get("data_infrastructure_present"):
        return HardFilterResult(passed=False, reason="data_infrastructure_present")

    if postings.get("data_engineering_hiring"):
        return HardFilterResult(passed=False, reason="data_engineering_hiring")

    if cnpj.get("verified") and cnpj.get("status") and cnpj["status"] != "ATIVA":
        return HardFilterResult(passed=False, reason=f"cnpj_status_{cnpj['status'].lower()}")

    headcount_result = _check_headcount(company.get("headcount_range"), filters, strict)
    if not headcount_result.passed:
        return headcount_result

    year_result = _check_founded_year(company, cnpj, filters)
    if not year_result.passed:
        return year_result

    return HardFilterResult(passed=True)


def _check_headcount(headcount_range: Optional[str], filters: dict, strict: bool) -> HardFilterResult:
    if not headcount_range:
        return HardFilterResult(passed=True)
    try:
        parts = headcount_range.replace("+", "-999").split("-")
        low, high = int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return HardFilterResult(passed=True)

    f_min, f_max = filters["headcount_min"], filters["headcount_max"]
    if strict:
        if low >= f_min and high <= f_max:
            return HardFilterResult(passed=True)
    else:
        if low <= f_max and high >= f_min:
            return HardFilterResult(passed=True)

    return HardFilterResult(passed=False, reason=f"headcount_range '{headcount_range}' outside [{f_min},{f_max}]")


def _check_founded_year(company: dict, cnpj: dict, filters: dict) -> HardFilterResult:
    year = cnpj.get("opening_year") if cnpj.get("verified") else company.get("founded_year")
    year_min = filters.get("founded_year_min")
    year_max = filters.get("founded_year_max")

    if not year or not year_min or not year_max:
        return HardFilterResult(passed=True)

    if year_min <= year <= year_max:
        return HardFilterResult(passed=True)

    return HardFilterResult(passed=False, reason=f"founded_year {year} outside [{year_min},{year_max}]")
