from __future__ import annotations

from typing import ClassVar

from django.core.files.base import ContentFile
from django.core.files.storage import Storage


class MemoryStorage(Storage):
    objects: ClassVar[dict[str, bytes]] = {}
    fail_next_target: ClassVar[str | None] = None

    def _open(self, name, mode="rb"):
        try:
            value = self.objects[name]
        except KeyError as exc:
            raise FileNotFoundError(name) from exc
        return ContentFile(value, name=name)

    def _save(self, name, content):
        if name == self.fail_next_target:
            self.fail_next_target = None
            raise OSError("injected storage write failure")
        if hasattr(content, "seek"):
            content.seek(0)
        self.objects[name] = content.read()
        return name

    def delete(self, name):
        self.objects.pop(name, None)

    def exists(self, name):
        return name in self.objects

    def size(self, name):
        return len(self.objects[name])

    def url(self, name):
        return f"https://storage.invalid/{name}"

    def path(self, name):
        raise NotImplementedError

    def listdir(self, path):
        prefix = f"{path.rstrip('/')}/" if path else ""
        dirs, files = set(), []
        for name in self.objects:
            if not name.startswith(prefix):
                continue
            rest = name[len(prefix):]
            if "/" in rest:
                dirs.add(rest.split("/", 1)[0])
            else:
                files.append(rest)
        return sorted(dirs), sorted(files)


def memory_storage_bytes(name: str) -> bytes:
    return MemoryStorage.objects[name]
