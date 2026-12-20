"""Bound the tested GeoNoXT Django compatibility overrides to pinned distributions."""
import base64
import csv
import hashlib
import io
import re
from importlib import metadata
from pathlib import Path

VERSIONS = {
    "django-geonode-mapstore-client": "5.1.0.dev0",
    "geonode-dynamic-rest": "2.3.0.3",
    "geonode-pinax-notifications": "6.0.0.4",
}


def align(dist_info):
    path = Path(dist_info)
    meta = path / "METADATA"
    original = meta.read_text()
    lines = original.splitlines(keepends=True)
    count = 0
    for i, line in enumerate(lines):
        if re.match(r"(?i)^Requires-Dist:\s*django(?=[\s(<>=;\[])", line):
            lines[i], n = re.subn(r"<\s*5\.3(?:\.0)?(?![\d.])", "<6.2", line)
            count += n
    if count != 1:
        raise RuntimeError(f"{path.name}: expected one Django upper bound, got {count}")
    content = "".join(lines).encode()
    record = path / "RECORD"
    rows = list(csv.reader(io.StringIO(record.read_text())))
    key = path.name + "/METADATA"
    matches = [row for row in rows if row[0] == key]
    if len(matches) != 1:
        raise RuntimeError(f"{path.name}: missing metadata RECORD entry")
    digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode()
    matches[0][1:] = ["sha256=" + digest, str(len(content))]
    output = io.StringIO(newline="")
    csv.writer(output, lineterminator="\n").writerows(rows)
    meta.write_bytes(content)
    record.write_text(output.getvalue())


def main():
    if metadata.version("Django") != "6.1.3":
        raise RuntimeError("Review compatibility overrides before changing Django")
    for name, version in VERSIONS.items():
        dist = metadata.distribution(name)
        if dist.version != version:
            raise RuntimeError(f"Review compatibility override for {name} {dist.version}")
        align(dist._path)
        print(f"Applied tested Django compatibility range to {name} {version}")


if __name__ == "__main__":
    main()
