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


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _exit_codes(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower().replace("_", "") == "exitcode" and isinstance(item, (int, str)):
                try:
                    yield int(item)
                except (TypeError, ValueError):
                    continue
            else:
                yield from _exit_codes(item)
    elif isinstance(value, list):
        for item in value:
            yield from _exit_codes(item)


def summarize(execution: dict, entries: list[dict], tasks=None, probe=None) -> list[str]:
    output = []
    if probe:
        output.append(f"Probe: {probe}")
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

    severity_counts = {}
    for entry in entries:
        severity = entry.get("severity")
        if severity:
            severity_counts[severity] = severity_counts.get(severity, 0) + 1
    if entries:
        counts = ", ".join(f"{key}={value}" for key, value in sorted(severity_counts.items()))
        output.append(f"Cloud Logging entries: {len(entries)}" + (f" ({counts})" if counts else ""))
    else:
        output.append("No Cloud Logging entries matched this execution.")

    seen = set()
    for entry in entries:
        payload = entry.get("textPayload") or entry.get("jsonPayload") or entry.get("protoPayload") or {}
        for payload_text in _strings(payload):
            for line in payload_text.splitlines():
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

    if entries and not seen:
        if any(entry.get("severity") in {"ERROR", "CRITICAL", "ALERT", "EMERGENCY"} for entry in entries):
            output.append("Cloud Logging contains an error entry, but no test or traceback summary was parseable.")
        else:
            output.append("Cloud Logging had no test or traceback summary lines.")

    codes = list(_exit_codes(tasks)) if tasks is not None else []
    if codes:
        for code in codes:
            output.append(f"Cloud Run task exit code: {code}")
    elif tasks:
        output.append("Cloud Run task details were returned without an exitCode field.")
    else:
        output.append("Cloud Run task details unavailable.")
    return output


def main() -> int:
    if len(sys.argv) not in (3, 5):
        print("usage: summarize_cloud_run_execution.py EXECUTION_JSON LOGS_JSON [TASKS_JSON PROBE]", file=sys.stderr)
        return 2
    execution = _read_json(sys.argv[1])
    entries = _read_json(sys.argv[2])
    if not isinstance(entries, list):
        entries = []
    tasks = _read_json(sys.argv[3]) if len(sys.argv) == 5 else None
    probe = sys.argv[4] if len(sys.argv) == 5 else None
    for line in summarize(execution, entries, tasks, probe):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
