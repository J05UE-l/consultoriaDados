from typing import Any


def flatten_record(record: dict) -> dict:
    c = record.get("company", {})
    ct = record.get("contact", {})
    t = record.get("tech_stack", {})
    cnpj = record.get("cnpj_verification", {})
    jp = record.get("job_postings", {})
    s = record.get("scoring", {})
    dims = s.get("dimensions", {})
    d = record.get("dedup", {})

    return {
        "domain": _str(c.get("domain")),
        "company_name": _str(c.get("name")),
        "tier": _str(s.get("tier")),
        "final_score": _val(s.get("final_score")),
        "niche": _str(c.get("niche")),
        "hq_city": _str(c.get("hq_city")),
        "location": _str(c.get("location")),
        "headcount_range": _str(c.get("headcount_range")),
        "founded_year": _val(c.get("founded_year")),
        "founded_year_source": _str(c.get("founded_year_source")),
        "cnpj": _str(cnpj.get("cnpj")),
        "cnpj_status": _str(cnpj.get("status")),
        "cnpj_verified": _val(cnpj.get("verified")),
        "linkedin_url": _str(c.get("linkedin_url")),
        "description": _str(c.get("description")),
        "funding_stage": _str(c.get("funding_stage")),
        "tech_stack_detected": _list(t.get("detected")),
        "positive_signals": _list(t.get("positive_signals_found")),
        "data_infrastructure_present": _val(t.get("data_infrastructure_present")),
        "data_engineering_hiring": _val(jp.get("data_engineering_hiring")),
        "data_adjacent_roles": _val(jp.get("data_adjacent_roles")),
        "total_open_roles": _val(jp.get("total_open_roles")),
        "niche_fit_score": _val(dims.get("niche_fit", {}).get("score")),
        "data_infra_score": _val(dims.get("absence_of_data_infrastructure", {}).get("score")),
        "size_fit_score": _val(dims.get("size_fit", {}).get("score")),
        "seniority_score": _val(dims.get("seniority_of_contact", {}).get("score")),
        "contact_name": _str(ct.get("name")),
        "contact_role": _str(ct.get("role")),
        "contact_email": _str(ct.get("email")),
        "email_confidence": _val(ct.get("email_confidence")),
        "contact_linkedin": _str(ct.get("linkedin_url")),
        "contact_source": _str(ct.get("source")),
        "revisit": _val(d.get("revisit")),
        "score_direction": _str(d.get("score_direction")),
        "times_seen": _val(d.get("times_seen")),
        "source": _str(record.get("source")),
        "scraped_at": _str(record.get("scraped_at")),
        "warnings": _list(record.get("warnings")),
    }


def _str(v: Any) -> str:
    return str(v) if v is not None else ""


def _val(v: Any) -> Any:
    return v if v is not None else ""


def _list(v: Any) -> str:
    if isinstance(v, list):
        return ";".join(str(i) for i in v)
    return ""
