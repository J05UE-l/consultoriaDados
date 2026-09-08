import pytest
import respx
import httpx
from llm_client import LLMClient
from scoring.niche_fit import score_niche_fit


@pytest.fixture
def client():
    return LLMClient(provider="ollama", base_url="http://ollama:11434", model="qwen2.5:14b")


@pytest.mark.asyncio
async def test_exact_match_returns_1(client):
    score = await score_niche_fit(
        niche="fintech",
        target_niches=["fintech", "healthtech"],
        client=client,
    )
    assert score == 1.0


@pytest.mark.asyncio
async def test_null_niche_returns_0_30(client):
    score = await score_niche_fit(
        niche=None,
        target_niches=["fintech"],
        client=client,
    )
    assert score == 0.30


@respx.mock
@pytest.mark.asyncio
async def test_non_matching_niche_calls_llm_and_returns_similarity(client):
    respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={
            "message": {"role": "assistant", "content": "0.72"}
        })
    )
    score = await score_niche_fit(
        niche="software financeiro",
        target_niches=["fintech"],
        client=client,
    )
    assert 0.0 <= score <= 1.0
