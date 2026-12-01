"""OpenAI-compatible provider (Groq, OpenAI, etc.). Key comes from env only and
this provider is NEVER selected automatically — only when explicitly assigned."""
import time

import httpx

from app.core.config import get_settings
from app.providers.base import ChatMessage, ChatResponse, ToolCall, ToolSpec


class OpenAICompatProvider:
    def __init__(self, name: str, api_key: str, base_url: str) -> None:
        self.name = name
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    async def available(self) -> bool:
        return bool(self.api_key)

    async def list_models(self) -> list[str]:
        if not self.api_key:
            return []
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(
                    f"{self.base_url}/models",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                return [m["id"] for m in r.json().get("data", [])]
        except Exception:
            return []

    async def chat(
        self,
        messages: list[ChatMessage],
        tools: list[ToolSpec] | None = None,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        timeout: float = 120.0,
    ) -> ChatResponse:
        if not self.api_key or not model:
            raise RuntimeError(f"Provider {self.name} not configured or no model assigned")
        if get_settings().zero_budget_mode:
            raise RuntimeError(
                f"ZERO_BUDGET_MODE: metered provider '{self.name}' blocked")
        def _ser(m: ChatMessage) -> dict:
            d: dict = {"role": m.role, "content": m.content}
            if m.name:
                d["name"] = m.name
            if m.role == "tool":
                # Required by OpenAI-compatible APIs: links the result to the
                # assistant tool_call that requested it.
                d["tool_call_id"] = m.tool_call_id or m.name
            if m.role == "assistant" and m.tool_calls:
                d["tool_calls"] = [
                    {"id": tc.id, "type": "function",
                     "function": {"name": tc.name, "arguments": tc.arguments}}
                    for tc in m.tool_calls
                ]
            return d

        msgs = [_ser(m) for m in messages]
        payload: dict = {
            "model": model,
            "messages": msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ]
        start = time.monotonic()
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
            r.raise_for_status()
            data = r.json()
        latency = int((time.monotonic() - start) * 1000)
        choice = data["choices"][0]["message"]
        tool_calls = [
            ToolCall(
                id=tc.get("id", f"call_{i}"),
                name=tc.get("function", {}).get("name", ""),
                arguments=_parse_args(tc.get("function", {}).get("arguments")),
            )
            for i, tc in enumerate(choice.get("tool_calls") or [])
        ]
        usage = data.get("usage", {})
        return ChatResponse(
            content=choice.get("content") or "",
            tool_calls=tool_calls,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            model=model,
            provider=self.name,
            latency_ms=latency,
        )


def _parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    import json

    try:
        return json.loads(raw or "{}")
    except Exception:
        return {}
