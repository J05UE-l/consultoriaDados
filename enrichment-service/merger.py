from models import JobResults


def merge_results(record: dict, jobs: JobResults) -> dict:
    record = dict(record)
    record["contact"] = _merge_contact(record.get("contact", {}), jobs.contact.model_dump())
    record["tech_stack"] = jobs.tech_stack.model_dump()
    record["cnpj_verification"] = jobs.cnpj_verification.model_dump()
    record["job_postings"] = jobs.job_postings.model_dump()
    return record


def _merge_contact(existing: dict, new: dict) -> dict:
    merged = dict(existing)
    for key, value in new.items():
        if merged.get(key) is None and value is not None:
            merged[key] = value
    return merged
