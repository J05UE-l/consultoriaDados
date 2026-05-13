import pytest
import respx
import httpx
from agent import OllamaAgent, AgentResponse


@respx.mock
@pytest.mark.asyncio
async def test_agent_sends_page_content_to_ollama():
    route = respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={
            "message": {
                "role": "assistant",
                "content": '{"company": {"name": "Foo", "domain": "foo.com"}, "confidence_score": 0.8}'
            }
        })
    )
    agent = OllamaAgent(
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
        system_prompt="You are a scraper.",
    )
    response = await agent.extract(page_content="<html>Foo Ltd</html>")
    assert route.called
    assert isinstance(response, AgentResponse)
    assert response.data.get("company", {}).get("name") == "Foo"


@respx.mock
@pytest.mark.asyncio
async def test_agent_returns_empty_on_invalid_json():
    respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={
            "message": {"role": "assistant", "content": "I cannot find any company here."}
        })
    )
    agent = OllamaAgent(
        ollama_url="http://ollama:11434",
        model="qwen2.5:14b",
        system_prompt="You are a scraper.",
    )
    response = await agent.extract(page_content="<html>nothing</html>")
    assert response.data == {}
    assert response.confidence_score == 0.0
