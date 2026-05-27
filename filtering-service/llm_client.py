"""Unified async LLM client supporting Ollama and OpenAI-compatible APIs."""

import json
import os
import re
from typing import Optional

import httpx


class LLMClient:
    """Async LLM client that works with local Ollama or external OpenAI-compatible APIs.

    Usage:
        client = LLMClient(
            provider="openai",
            api_key=os.getenv("OPENAI_API_KEY"),
            model="gpt-4o-mini",
        )
        response = await client.chat(
            messages=[
                {"role": "system", "content": "You are a researcher."},
                {"role": "user", "content": "Extract data from this page..."},
            ]
        )
    """

    def __init__(
        self,
        provider: str = "ollama",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: str = "qwen2.5:14b",
    ):
        self.provider = provider.lower().strip()
        self.api_key = api_key
        self.model = model

        if self.provider == "ollama":
            self.base_url = (base_url or "http://localhost:11434").rstrip("/")
        elif self.provider in ("openai",):
            self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
            self.api_key = api_key or os.getenv("OPENAI_API_KEY")
            if not self.api_key:
                raise ValueError(
                    "OpenAI provider requires an api_key or OPENAI_API_KEY env var"
                )
        else:
            raise ValueError(f"Unsupported LLM provider: {provider}")

    async def chat(
        self,
        messages: list[dict],
        temperature: float = 0.0,
        timeout: float = 60.0,
    ) -> str:
        """Send a chat request and return the assistant's text response."""
        if self.provider == "ollama":
            return await self._chat_ollama(messages, temperature, timeout)
        return await self._chat_openai(messages, temperature, timeout)

    async def _chat_ollama(
        self,
        messages: list[dict],
        temperature: float,
        timeout: float,
    ) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "messages": messages,
            "options": {"temperature": temperature},
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=timeout,
            )
            response.raise_for_status()
            return response.json()["message"]["content"]

    async def _chat_openai(
        self,
        messages: list[dict],
        temperature: float,
        timeout: float,
    ) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=timeout,
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]


def extract_json(text: str) -> Optional[dict]:
    """Extract the first JSON object from a text string."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group())
    except json.JSONDecodeError:
        return None


def extract_number(text: str) -> Optional[float]:
    """Extract the first float/int from a text string."""
    match = re.search(r"\d+\.\d+|\d+", text.strip())
    if match:
        try:
            return float(match.group())
        except ValueError:
            return None
    return None
