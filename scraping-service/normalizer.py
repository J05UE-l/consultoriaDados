from models import RawRecord, CompanyInfo, ContactInfo

_FIELD_MAP = {
    "crunchbase": {
        "name": "name",
        "domain": "domain",
        "location": "location",
        "founded_year": "founded",
        "headcount_range": "employees",
        "niche": "category",
        "description": "description",
        "linkedin_url": "linkedin",
        "funding_stage": "funding",
        "hq_city": "city",
    },
    "linkedin": {
        "name": "name",
        "domain": "website",
        "location": "headquarters",
        "founded_year": "founded_year",
        "headcount_range": "company_size",
        "niche": "industry",
        "description": "about",
        "linkedin_url": "profile_url",
        "hq_city": "city",
    },
    "google": {
        "name": "name",
        "domain": "domain",
        "location": "location",
        "founded_year": "founded_year",
        "headcount_range": "headcount",
        "niche": "niche",
        "description": "description",
        "linkedin_url": "linkedin_url",
    },
}


def normalize_record(
    raw: dict,
    source: str,
    run_id: str,
    scraped_at: str,
    confidence_score: float,
) -> RawRecord:
    mapping = _FIELD_MAP.get(source, {})

    def get(field: str):
        src_key = mapping.get(field, field)
        return raw.get(src_key)

    company = CompanyInfo(
        name=get("name"),
        domain=get("domain"),
        location=get("location"),
        founded_year=_parse_year(get("founded_year")),
        founded_year_source=source if get("founded_year") else None,
        headcount_range=get("headcount_range"),
        niche=get("niche"),
        description=get("description"),
        linkedin_url=get("linkedin_url"),
        funding_stage=get("funding_stage"),
        hq_city=get("hq_city"),
    )

    contact = ContactInfo(
        name=raw.get("contact_name"),
        role=raw.get("contact_role"),
        linkedin_url=raw.get("contact_linkedin"),
        email=raw.get("contact_email"),
    )

    return RawRecord(
        run_id=run_id,
        source=source,
        scraped_at=scraped_at,
        confidence_score=confidence_score,
        company=company,
        contact=contact,
    )


def _parse_year(value) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value)[:4])
    except (ValueError, TypeError):
        return None
