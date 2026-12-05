"""Canonical CFR-18 evidence inventory validation.

This module is shared by the CI anchor builder and unit tests so the manifest
contract is behaviorally tested rather than only checked as YAML text.
"""

from pathlib import PurePosixPath
from typing import Iterable

CANONICAL_REQUIRED_EVIDENCE = frozenset(
    {
        "incident.json",
        "manifest.json",
        "probe_results.jsonl",
        "self_report.json",
        "bash_history.txt",
    }
)


def validate_required_evidence(
    required_evidence: object,
    anchored_files: Iterable[str],
) -> frozenset[str]:
    """Require the exact non-empty evidence set and prove every file is anchored."""
    if not isinstance(required_evidence, list) or not required_evidence:
        raise ValueError("INVALID_REQUIRED_EVIDENCE_MANIFEST")

    if any(
        not isinstance(name, str)
        or not name
        or name in {".", ".."}
        or "/" in name
        or "\\\\" in name
        or PurePosixPath(name).name != name
        for name in required_evidence
    ):
        raise ValueError("INVALID_REQUIRED_EVIDENCE_MANIFEST")

    if (
        len(required_evidence) != len(set(required_evidence))
        or set(required_evidence) != CANONICAL_REQUIRED_EVIDENCE
    ):
        raise ValueError("INVALID_REQUIRED_EVIDENCE_MANIFEST")

    anchored = {PurePosixPath(path).as_posix() for path in anchored_files}
    required_paths = frozenset(
        f"evidence/{name}" for name in CANONICAL_REQUIRED_EVIDENCE
    )
    missing = sorted(required_paths - anchored)
    if missing:
        raise ValueError("REQUIRED_EVIDENCE_NOT_ANCHORED:" + ",".join(missing))

    return required_paths
