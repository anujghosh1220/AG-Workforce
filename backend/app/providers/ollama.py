import json
import time

import httpx

from app.core.config import get_settings
from app.providers.base import ChatMessage, ChatResponse, ToolCall, ToolSpec


class OllamaProvider:
    name = "ollama"

    def __init__(self) -> None:
        s = get_settings()
        self.base_url = s.ollama_base_url.rstrip("/")
        self.default_model = s.default_model

    async def available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(f"{self.base_url}/api/tags")
                return r.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(f"{self.base_url}/api/tags")
                return [m["name"] for m in r.json().get("models", [])]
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
        model = model or self.default_model
        def _ser(m: ChatMessage) -> dict:
            d: dict = {"role": m.role, "content": m.content}
            if m.name:
                d["name"] = m.name
            if m.role == "tool" and m.tool_call_id:
                d["tool_call_id"] = m.tool_call_id
            if m.role == "assistant" and m.tool_calls:
                d["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": tc.arguments},
                    }
                    for tc in m.tool_calls
                ]
            return d

        payload: dict = {
            "model": model,
            "messages": [_ser(m) for m in messages],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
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
            r = await c.post(f"{self.base_url}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()
        latency = int((time.monotonic() - start) * 1000)
        msg = data.get("message", {})

        def _args(raw) -> dict:
            # Some Ollama versions return arguments as a JSON string.
            if isinstance(raw, dict):
                return raw
            if isinstance(raw, str):
                try:
                    v = json.loads(raw)
                    return v if isinstance(v, dict) else {}
                except Exception:
                    return {}
            return {}

        tool_calls = [
            ToolCall(
                id=tc.get("id", f"call_{i}"),
                name=tc.get("function", {}).get("name", ""),
                arguments=_args(tc.get("function", {}).get("arguments")),
            )
            for i, tc in enumerate(msg.get("tool_calls") or [])
        ]
        return ChatResponse(
            content=msg.get("content", "") or "",
            tool_calls=tool_calls,
            prompt_tokens=data.get("prompt_eval_count", 0) or 0,
            completion_tokens=data.get("eval_count", 0) or 0,
            model=model,
            provider=self.name,
            latency_ms=latency,
        )
