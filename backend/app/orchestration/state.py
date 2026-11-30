"""Shared orchestration cancellation state (avoids circular imports)."""
import asyncio

_cancel_events: dict[int, asyncio.Event] = {}


def request_cancel(mission_id: int) -> None:
    ev = _cancel_events.get(mission_id)
    if ev is None:
        ev = asyncio.Event()
        _cancel_events[mission_id] = ev
    ev.set()


def is_cancelled(mission_id: int | None) -> bool:
    if not mission_id:
        return False
    ev = _cancel_events.get(mission_id)
    return bool(ev and ev.is_set())


def clear_cancel(mission_id: int) -> None:
    """Reset cancellation so a retried mission can run again."""
    _cancel_events.pop(mission_id, None)
