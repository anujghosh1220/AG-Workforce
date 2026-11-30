from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ChatMessage:
    role: str  # system | user | assistant | tool
    content: str
    name: str = ""
    tool_calls: list["ToolCall"] | None = None
    # OpenAI-compatible APIs require tool result messages to carry the id of
    # the tool_call they answer.
    tool_call_id: str = ""


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ChatResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    provider: str = ""
    latency_ms: int = 0


class ModelProvider(Protocol):
    name: str

    async def chat(
        self,
        messages: list[ChatMessage],
        tools: list[ToolSpec] | None = None,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        timeout: float = 120.0,
    ) -> ChatResponse: ...

    async def available(self) -> bool: ...

    async def list_models(self) -> list[str]: ...
