import pytest
import respx
import httpx
from scoring.niche_fit import score_niche_fit


@pytest.mark.asyncio
async def test_exact_match_returns_1():
    score = await score_niche_fit(
        niche="fintech",
        target_niches=["fintech", "healthtech"],
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
    )
    assert score == 1.0


@pytest.mark.asyncio
async def test_null_niche_returns_0_30():
    score = await score_niche_fit(
        niche=None,
        target_niches=["fintech"],
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
    )
    assert score == 0.30


@respx.mock
@pytest.mark.asyncio
async def test_non_matching_niche_calls_ollama_and_returns_similarity():
    respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={
            "message": {"role": "assistant", "content": "0.72"}
        })
    )
    score = await score_niche_fit(
        niche="software financeiro",
        target_niches=["fintech"],
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
    )
    assert 0.0 <= score <= 1.0
