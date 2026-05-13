import json
import re
from dataclasses import dataclass, field
import httpx


@dataclass
class AgentResponse:
    data: dict = field(default_factory=dict)
    confidence_score: float = 0.0


class OllamaAgent:
    def __init__(self, ollama_url: str, model: str, system_prompt: str):
        self._url = ollama_url
        self._model = model
        self._system_prompt = system_prompt

    async def extract(self, page_content: str) -> AgentResponse:
        payload = {
            "model": self._model,
            "stream": False,
            "messages": [
                {"role": "system", "content": self._system_prompt},
                {
                    "role": "user",
                    "content": (
                        "Extract company information from the following page. "
                        "Return a JSON object with company fields and a confidence_score between 0.0 and 1.0.\n\n"
                        f"{page_content[:8000]}"
                    ),
                },
            ],
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self._url}/api/chat", json=payload, timeout=60.0
            )
        content = response.json()["message"]["content"]
        return self._parse_response(content)

    def _parse_response(self, content: str) -> AgentResponse:
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if not match:
            return AgentResponse()
        try:
            data = json.loads(match.group())
            score = float(data.pop("confidence_score", 0.0))
            return AgentResponse(data=data, confidence_score=score)
        except (json.JSONDecodeError, ValueError):
            return AgentResponse()
