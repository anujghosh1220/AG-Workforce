"""Central tool registry. Every tool call is permission-checked against the
calling agent's allow-list and logged for audit."""
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable


@dataclass
class ToolContext:
    user_id: int
    agent_id: str
    mission_id: int | None = None
    task_id: int | None = None
    db: Any = None  # AsyncSession, injected by runtime
    # Agent's permitted Brain kinds; None = unrestricted, [] = no access.
    memory_kinds: list[str] | None = None


@dataclass
class ToolDef:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[ToolContext, dict[str, Any]], Awaitable[str]]
    risk: str = "read"  # read | internal_write | draft_external
    requires_mission: bool = False


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDef] = {}

    def register(self, tool: ToolDef) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDef | None:
        return self._tools.get(name)

    def allowed_for(self, allowed: list[str]) -> list[ToolDef]:
        return [self._tools[n] for n in allowed if n in self._tools]

    def specs_for(self, allowed: list[str]) -> list[dict]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            }
            for t in self.allowed_for(allowed)
        ]


registry = ToolRegistry()


def args_hash(args: dict) -> str:
    return hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()[:32]
