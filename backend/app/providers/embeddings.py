"""Local embedding provider — Ollama /api/embed. Falls back gracefully: if the
model or service is unavailable, callers get None and retrieval degrades to
keyword/metadata search. Embeddings are computed once per content version."""
import hashlib
import time
from typing import Optional

import httpx

from app.core.config import get_settings

# Re-probe a negative availability result after this many seconds — Ollama
# may have been started after the app, and embeddings must recover without
# a backend restart.
_NEGATIVE_TTL = 60.0


class EmbeddingProvider:
    def __init__(self) -> None:
        s = get_settings()
        self.base_url = s.ollama_base_url.rstrip("/")
        self.model = s.embedding_model
        self.dim = s.embedding_dim
        self._available: Optional[bool] = None
        self._checked_at: float = 0.0

    async def available(self) -> bool:
        if self._available is True:
            return True
        if self._available is False and \
                time.monotonic() - self._checked_at < _NEGATIVE_TTL:
            return False
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(f"{self.base_url}/api/tags")
                models = [m["name"] for m in r.json().get("models", [])]
                self._available = any(
                    self.model in m or m.startswith(self.model.split(":")[0])
                    for m in models
                )
        except Exception:
            self._available = False
        self._checked_at = time.monotonic()
        return self._available

    async def embed(self, text: str) -> list[float] | None:
        if not text or not await self.available():
            return None
        try:
            async with httpx.AsyncClient(timeout=60) as c:
                r = await c.post(
                    f"{self.base_url}/api/embed",
                    json={"model": self.model, "input": text[:8000]},
                )
                r.raise_for_status()
                emb = r.json()["embeddings"][0]
                # Wrong-dimension vectors silently score 0.0 forever —
                # reject them so rebuild_embeddings can retry later.
                return emb if len(emb) == self.dim else None
        except Exception:
            return None

    async def embed_batch(self, texts: list[str]) -> list[list[float] | None]:
        return [await self.embed(t) for t in texts]


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]
