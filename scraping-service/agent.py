import json
import re
from dataclasses import dataclass, field

from llm_client import LLMClient, extract_json


@dataclass
class AgentResponse:
    data: dict = field(default_factory=dict)
    confidence_score: float = 0.0


class LLMAgent:
    def __init__(self, client: LLMClient, system_prompt: str):
        self._client = client
        self._system_prompt = system_prompt

    async def extract(self, page_content: str) -> AgentResponse:
        messages = [
            {"role": "system", "content": self._system_prompt},
            {
                "role": "user",
                "content": (
                    "Extract company information from the following page. "
                    "Return a JSON object with company fields and a confidence_score between 0.0 and 1.0.\n\n"
                    f"{page_content[:8000]}"
                ),
            },
        ]
        content = await self._client.chat(messages, temperature=0.0, timeout=60.0)
        return self._parse_response(content)

    def _parse_response(self, content: str) -> AgentResponse:
        data = extract_json(content)
        if data is None:
            return AgentResponse()
        try:
            score = float(data.pop("confidence_score", 0.0))
            return AgentResponse(data=data, confidence_score=score)
        except (ValueError, TypeError):
            return AgentResponse()
