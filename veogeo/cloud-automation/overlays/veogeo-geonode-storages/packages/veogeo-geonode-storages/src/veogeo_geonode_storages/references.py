from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from .exceptions import InvalidStorageRef

_ALIAS_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,62}$")


@dataclass(frozen=True, slots=True)
class StorageRef:
    """Portable reference to a named object in a Django storage alias."""

    storage: str
    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.storage, str) or not _ALIAS_RE.fullmatch(self.storage):
            raise InvalidStorageRef("Storage alias must be a valid non-empty identifier")
        if not isinstance(self.name, str) or not self.name:
            raise InvalidStorageRef("Storage object name must be non-empty")
        if "\x00" in self.name or "\\" in self.name:
            raise InvalidStorageRef("Storage object name contains an invalid character")
        if self.name.startswith("/"):
            raise InvalidStorageRef("Storage object name must be relative")
        segments = self.name.split("/")
        if any(segment in ("", ".", "..") for segment in segments):
            raise InvalidStorageRef("Storage object name contains an unsafe path segment")

    def as_dict(self) -> dict[str, str]:
        return {"storage": self.storage, "name": self.name}

    def as_uri(self) -> str:
        """Return a stable, credential-free URI for legacy string fields."""
        return f"storage://{self.storage}/{quote(self.name, safe='/')}"

    @classmethod
    def from_value(cls, value: Any, *, default_storage: str | None = None) -> "StorageRef":
        if isinstance(value, cls):
            return value
        if isinstance(value, dict):
            return cls(storage=value.get("storage", default_storage), name=value.get("name"))
        if isinstance(value, str) and value.startswith("storage://"):
            parsed = urlsplit(value)
            return cls(storage=parsed.netloc, name=unquote(parsed.path.lstrip("/")))
        if isinstance(value, str) and default_storage:
            return cls(storage=default_storage, name=value)
        raise InvalidStorageRef("Expected a StorageRef or a {storage, name} mapping")
