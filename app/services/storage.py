from __future__ import annotations

from pathlib import Path

from ..config import get_settings


class LocalObjectStorage:
    """Object storage stub that keeps artifacts under a local directory.

    The production deployment swaps this class for the object storage client;
    callers only depend on ``put``, ``read`` and ``exists``.
    """

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or get_settings().storage_root)

    def _resolve(self, key: str) -> Path:
        if not key or key.startswith("/") or ".." in Path(key).parts:
            raise ValueError(f"invalid object key: {key!r}")
        return self.root / key

    def put(self, key: str, data: bytes) -> str:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return key

    def read(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()


def get_storage() -> LocalObjectStorage:
    return LocalObjectStorage()
