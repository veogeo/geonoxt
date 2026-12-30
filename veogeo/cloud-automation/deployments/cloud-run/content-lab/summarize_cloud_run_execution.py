#!/usr/bin/env python3
"""Print a redacted summary for a failed Cloud Run acceptance execution."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def _read_json(path: str):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def summarize(execution: dict, entries: list[dict]) -> list[str]:
    output = []
    metadata = execution.get("metadata") or {}
    status = execution.get("status") or {}
    name = metadata.get("name")
    if name:
        output.append(f"Cloud Run execution: {name}")
    counts = [f"{key}={status[key]}" for key in ("succeededCount", "failedCount", "cancelledCount") if key in status]
    if counts:
        output.append("Task counts: " + ", ".join(counts))
    for condition in status.get("conditions") or []:
        kind = condition.get("type", "condition")
        state = condition.get("state", condition.get("status", "unknown"))
        reason = condition.get("reason")
        output.append(f"Execution {kind}: {state}" + (f" ({reason})" if reason else ""))

    seen = set()
    for entry in entries:
        payload = entry.get("textPayload")
        if not isinstance(payload, str):
            payload = (entry.get("jsonPayload") or {}).get("message", "")
        if not isinstance(payload, str):
            continue
        for line in payload.splitlines():
            match = re.search(r"\b(?:FAIL|ERROR):\s*([A-Za-z_][A-Za-z0-9_.]*)", line)
            if match:
                message = f"Test {match.group(1)} failed"
            elif re.search(r"\bRan\s+\d+\s+tests?\b", line):
                message = line.strip()
            elif re.search(r"\bFAILED\s*\(.*\)", line):
                message = re.search(r"\bFAILED\s*\([^)]*\)", line).group(0)
            else:
                location = re.search(r'File "([^"\n]+)", line (\d+), in ([A-Za-z_][A-Za-z0-9_]*)', line)
                error_type = re.search(r"\b([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception)):", line)
                if location:
                    message = f"Traceback location: {Path(location.group(1)).name}:{location.group(2)} ({location.group(3)})"
                elif error_type:
                    message = f"Exception type: {error_type.group(1)}"
                else:
                    continue
            if message not in seen:
                seen.add(message)
                output.append(message)

    if not seen:
        output.append("No test summary lines were available from Cloud Logging.")
    return output


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: summarize_cloud_run_execution.py EXECUTION_JSON LOGS_JSON", file=sys.stderr)
        return 2
    execution = _read_json(sys.argv[1])
    entries = _read_json(sys.argv[2])
    if not isinstance(entries, list):
        entries = []
    for line in summarize(execution, entries):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
