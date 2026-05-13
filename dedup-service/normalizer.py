from typing import Optional
from urllib.parse import urlparse


def normalize_domain(domain: Optional[str]) -> Optional[str]:
    if not domain:
        return None

    raw = domain.strip()
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw

    parsed = urlparse(raw)
    host = parsed.hostname or ""

    parts = host.split(".")
    if len(parts) > 2:
        # For .com.br style TLDs, keep last three parts
        if parts[-2] in ("com", "co", "org", "net", "gov") and len(parts[-1]) == 2:
            host = ".".join(parts[-3:])
        else:
            host = ".".join(parts[-2:])

    return host or None
