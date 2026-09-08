from typing import Optional

from llm_client import LLMClient, extract_number


async def score_niche_fit(
    niche: Optional[str],
    target_niches: list[str],
    client: LLMClient,
) -> float:
    if niche is None:
        return 0.30

    if niche.lower() in [n.lower() for n in target_niches]:
        return 1.0

    return await _llm_similarity(niche, target_niches, client)


async def _llm_similarity(niche: str, targets: list[str], client: LLMClient) -> float:
    prompt = (
        f"Rate the semantic similarity between '{niche}' and the following industry categories: "
        f"{', '.join(targets)}. Return only a float between 0.0 and 1.0."
    )
    try:
        content = await client.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            timeout=30.0,
        )
        num = extract_number(content)
        if num is not None:
            return min(max(num, 0.0), 1.0)
    except Exception:
        pass
    return 0.40
