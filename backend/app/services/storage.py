"""Storage abstraction for generated outputs.

Today: local filesystem under OUTPUT_DIR (the only supported backend).
The interface is deliberately small so a future object-storage backend
(S3/R2/MinIO) can implement the same three operations without touching
callers. See CLOUD_ARCHITECTURE.md.

Safety invariants enforced here for EVERY backend:
- filenames are generated server-side (slug + timestamp + uuid) — callers
  never supply paths;
- reads resolve and verify containment inside the storage root;
- writes are size-capped and text-only (outputs are founder-reviewed drafts).
"""
import os
import re
import tempfile
from pathlib import Path

from app.core.config import get_settings

MAX_OUTPUT_BYTES = 2_000_000  # 2 MB per document
_SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$")


class StorageError(Exception):
    pass


class LocalStorage:
    """Filesystem-backed store rooted at settings.output_dir."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root else Path(get_settings().output_dir)
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, name: str) -> Path:
        # Reject names Windows would silently mangle (trailing dots/spaces).
        if not _SAFE_NAME.match(name) or name != name.rstrip(". "):
            raise StorageError(f"unsafe filename: {name!r}")
        p = (self.root / name).resolve()
        if self.root.resolve() not in p.parents and p != self.root.resolve():
            raise StorageError("path escapes storage root")
        return p

    def write(self, name: str, content: str) -> Path:
        data = content.encode("utf-8")
        if len(data) > MAX_OUTPUT_BYTES:
            raise StorageError(
                f"output exceeds {MAX_OUTPUT_BYTES} bytes — split the document")
        p = self._resolve(name)
        # Atomic write: a crash mid-write must not leave a truncated file
        # that read() would happily return.
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, p)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return p

    def read(self, name: str) -> str | None:
        p = self._resolve(name)
        if not p.is_file():
            return None
        return p.read_text(encoding="utf-8", errors="replace")

    def exists(self, name: str) -> bool:
        try:
            return self._resolve(name).is_file()
        except StorageError:
            return False

    def list_names(self) -> list[str]:
        return sorted(p.name for p in self.root.iterdir() if p.is_file())

    def delete(self, name: str) -> bool:
        p = self._resolve(name)
        if p.is_file():
            p.unlink()
            return True
        return False


_storage: LocalStorage | None = None


def get_storage() -> LocalStorage:
    """Process-wide store. Swap this factory for a remote backend later —
    callers only see write/read/exists/list_names/delete."""
    global _storage
    if _storage is None:
        _storage = LocalStorage()
    return _storage
