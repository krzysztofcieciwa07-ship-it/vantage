"""Validate and expose the exact fault parameters generated for a CFR-18 run."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SUPPORTED_FAULT_VARIANTS = {"double_process"}


def resolve_runtime_parameters(incident: Any) -> tuple[str, int, int]:
    if not isinstance(incident, dict):
        raise ValueError("incident must be a JSON object")

    mutation = incident.get("mutation")
    if not isinstance(mutation, dict):
        raise ValueError("incident mutation is missing or invalid")

    variant = mutation.get("variant")
    if not isinstance(variant, str) or variant not in SUPPORTED_FAULT_VARIANTS:
        raise ValueError(f"unsupported CFR-18 runtime fault variant: {variant!r}")

    crash_after_ms = mutation.get("kill_delay_ms")
    queue_depth = mutation.get("queue_depth")
    if type(crash_after_ms) is not int or not 1 <= crash_after_ms <= 10_000:
        raise ValueError("incident kill_delay_ms must be an integer from 1 to 10000")
    if type(queue_depth) is not int or not 1 <= queue_depth <= 100:
        raise ValueError("incident queue_depth must be an integer from 1 to 100")

    return variant, crash_after_ms, queue_depth


def main() -> None:
    incident_path = ROOT / "evidence" / "incident.json"
    try:
        incident = json.loads(incident_path.read_text(encoding="utf-8"))
        variant, crash_after_ms, queue_depth = resolve_runtime_parameters(incident)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise SystemExit(f"CFR18_RUNTIME_BLOCKED: {exc}") from exc

    # These three validated tokens are consumed by the POSIX runner script.
    print(variant, crash_after_ms, queue_depth)


if __name__ == "__main__":
    main()
