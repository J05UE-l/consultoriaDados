import re
from typing import Optional
import httpx


async def score_niche_fit(
    niche: Optional[str],
    target_niches: list[str],
    ollama_url: str,
    model: str,
) -> float:
    if niche is None:
        return 0.30

    if niche.lower() in [n.lower() for n in target_niches]:
        return 1.0

    return await _ollama_similarity(niche, target_niches, ollama_url, model)


async def _ollama_similarity(niche: str, targets: list[str], url: str, model: str) -> float:
    prompt = (
        f"Rate the semantic similarity between '{niche}' and the following industry categories: "
        f"{', '.join(targets)}. Return only a float between 0.0 and 1.0."
    )
    payload = {
        "model": model,
        "stream": False,
        "messages": [{"role": "user", "content": prompt}],
    }
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(f"{url}/api/chat", json=payload, timeout=30.0)
        content = response.json()["message"]["content"].strip()
        match = re.search(r"\d+\.\d+|\d+", content)
        if match:
            return min(max(float(match.group()), 0.0), 1.0)
    except Exception:
        pass
    return 0.40
