"""Filesystem confinement for the repository tools.

Every path a tool receives is resolved against a single workspace root. Paths that
escape the root (``..``, absolute paths elsewhere, symlinks pointing outside) are
rejected before any file is opened.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from synapse_x.errors import InputError

MAX_FILE_BYTES = 1_000_000


@dataclass(frozen=True)
class Workspace:
    """A directory that tools may read from, and nothing outside it."""

    root: Path

    def __post_init__(self) -> None:
        resolved = self.root.expanduser().resolve()
        if not resolved.is_dir():
            raise InputError(f"workspace root is not a directory: {self.root}")
        object.__setattr__(self, "root", resolved)

    def resolve(self, path: str) -> Path:
        """Return the absolute path for ``path`` (relative to the root) if it stays inside the root."""
        if "\x00" in path:
            raise InputError("path contains a NUL byte")
        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        if not resolved.is_relative_to(self.root):
            raise InputError(f"path is outside the workspace root: {path}")
        if not resolved.exists():
            raise InputError(f"path does not exist: {path}")
        return resolved

    def relative(self, path: Path) -> str:
        """Render ``path`` relative to the root, using ``.`` for the root itself."""
        rel = path.resolve().relative_to(self.root).as_posix()
        return rel or "."

    def read_text(self, path: Path, max_bytes: int = MAX_FILE_BYTES) -> str:
        """Read a UTF-8 text file that has already been resolved inside the workspace."""
        if not path.is_file():
            raise InputError(f"not a file: {self.relative(path)}")
        size = path.stat().st_size
        if size > max_bytes:
            raise InputError(f"file is too large ({size} bytes, limit {max_bytes}): {self.relative(path)}")
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise InputError(f"file is not valid UTF-8: {self.relative(path)}") from exc
