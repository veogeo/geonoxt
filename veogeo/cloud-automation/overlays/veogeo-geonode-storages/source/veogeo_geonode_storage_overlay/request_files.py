"""Short-lived request staging for handlers that inspect filenames or ZIPs."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath

from django.conf import settings


class RequestFileStage:
    """Copy incoming multipart uploads to a private request-scoped directory."""

    def __init__(self, files):
        self.files = {key: value for key, value in files.items() if value}
        self.root = None
        self.paths = {}

    def create(self):
        if self.root:
            return self.paths
        temp_root = getattr(settings, "VEOGEO_STORAGES_TEMP_ROOT", tempfile.gettempdir())
        os.makedirs(temp_root, mode=0o700, exist_ok=True)
        self.root = tempfile.mkdtemp(prefix="veogeo-upload-", dir=temp_root)
        os.chmod(self.root, 0o700)
        used_names = set()
        try:
            for field, upload in self.files.items():
                original_name = getattr(upload, "name", None) or str(upload)
                name = PurePosixPath(str(original_name).replace("\\", "/")).name
                if not name or name in (".", ".."):
                    raise ValueError(f"Upload field {field!r} has no safe filename")
                if name in used_names:
                    base_name = f"{field}-{name}"
                    name = base_name
                    suffix = 2
                    while name in used_names:
                        name = f"{suffix}-{base_name}"
                        suffix += 1
                used_names.add(name)
                destination = Path(self.root) / name
                if hasattr(upload, "chunks"):
                    try:
                        upload.seek(0)
                    except (AttributeError, OSError):
                        pass
                    with destination.open("wb") as output:
                        for chunk in upload.chunks():
                            output.write(chunk)
                else:
                    source_path = Path(upload)
                    if not source_path.is_file():
                        raise FileNotFoundError(source_path)
                    shutil.copyfile(source_path, destination)
                destination.chmod(0o600)
                self.paths[field] = str(destination)
            return self.paths
        except Exception:
            self.close()
            raise

    def close(self):
        if self.root:
            shutil.rmtree(self.root, ignore_errors=True)
            self.root = None
        self.paths = {}
