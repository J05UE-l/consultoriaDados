import pytest
import respx
import httpx
from llm_client import LLMClient, extract_json, extract_number


class TestExtractJson:
    def test_extracts_first_json_object(self):
        text = 'Some text {"key": "value", "num": 42} more text'
        result = extract_json(text)
        assert result == {"key": "value", "num": 42}

    def test_returns_none_when_no_json(self):
        assert extract_json("no json here") is None

    def test_returns_none_on_invalid_json(self):
        assert extract_json("{ broken json") is None


class TestExtractNumber:
    def test_extracts_float(self):
        assert extract_number("The score is 0.72") == 0.72

    def test_extracts_int(self):
        assert extract_number("Result: 42") == 42.0

    def test_returns_none_when_no_number(self):
        assert extract_number("no numbers") is None


class TestLLMClientInit:
    def test_ollama_defaults(self):
        client = LLMClient(provider="ollama", model="qwen2.5:14b")
        assert client.provider == "ollama"
        assert client.base_url == "http://localhost:11434"
        assert client.model == "qwen2.5:14b"

    def test_openai_requires_api_key(self):
        with pytest.raises(ValueError, match="api_key"):
            LLMClient(provider="openai", model="gpt-4o")

    def test_openai_uses_base_url(self):
        client = LLMClient(
            provider="openai", api_key="sk-test", base_url="https://api.groq.com/openai/v1", model="llama3-8b"
        )
        assert client.base_url == "https://api.groq.com/openai/v1"

    def test_unsupported_provider_raises(self):
        with pytest.raises(ValueError, match="Unsupported"):
            LLMClient(provider="unknown")


@respx.mock
@pytest.mark.asyncio
async def test_chat_ollama():
    route = respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(200, json={
            "message": {"role": "assistant", "content": "Hello from Ollama"}
        })
    )
    client = LLMClient(provider="ollama", base_url="http://ollama:11434", model="qwen2.5:14b")
    response = await client.chat(messages=[{"role": "user", "content": "Hi"}])
    assert route.called
    assert response == "Hello from Ollama"


@respx.mock
@pytest.mark.asyncio
async def test_chat_openai():
    route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": "Hello from OpenAI"}}]
        })
    )
    client = LLMClient(provider="openai", api_key="sk-test", model="gpt-4o")
    response = await client.chat(messages=[{"role": "user", "content": "Hi"}])
    assert route.called
    request = route.calls[0].request
    assert request.headers["Authorization"] == "Bearer sk-test"
    assert response == "Hello from OpenAI"
