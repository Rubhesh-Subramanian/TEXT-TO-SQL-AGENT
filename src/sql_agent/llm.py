"""Provider-agnostic LLM wrapper. Set LLM_PROVIDER=anthropic|openai and the matching API key."""

from __future__ import annotations

import os
from typing import Protocol


class LLM(Protocol):
    def complete(self, system: str, prompt: str) -> str: ...


class AnthropicLLM:
    def __init__(self) -> None:
        import anthropic

        self.client = anthropic.Anthropic()
        self.model = os.getenv("LLM_MODEL", "claude-sonnet-5-5")

    def complete(self, system: str, prompt: str) -> str:
        msg = self.client.messages.create(model=self.model, max_tokens=600, system=system,
                                          messages=[{"role": "user", "content": prompt}])
        return msg.content[0].text


class OpenAILLM:
    def __init__(self) -> None:
        from openai import OpenAI

        self.client = OpenAI()
        self.model = os.getenv("LLM_MODEL", "gpt-4o-mini")

    def complete(self, system: str, prompt: str) -> str:
        r = self.client.chat.completions.create(
            model=self.model, messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
        return r.choices[0].message.content or ""


def get_llm() -> LLM:
    provider = os.getenv("LLM_PROVIDER", "").lower()
    if provider == "anthropic":
        return AnthropicLLM()
    if provider == "openai":
        return OpenAILLM()
    raise SystemExit("Set LLM_PROVIDER=anthropic or openai (and the API key) to run the agent.")
