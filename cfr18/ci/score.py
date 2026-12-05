import json
from datetime import datetime, timezone
from pathlib import Path

from .adaptive_window import observation_window_satisfied
from .evidence_vault import verify_bound_files, verify_chain

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"


def read_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def classify_automated_score(total: float) -> str:
    """Classify only the automated scenario; this function never awards MERIT."""
    if not isinstance(total, (int, float)) or isinstance(total, bool) or not 0 <= total <= 1:
        raise ValueError("automated score must be between 0 and 1")
    return "PASS" if total >= 0.60 else "FAIL"


def score():
    chain = verify_chain()
    if not chain["valid"]:
        raise SystemExit("SCORE VOID: evidence chain tampered")
    bound, reason = verify_bound_files()
    if not bound:
        raise SystemExit("SCORE VOID: " + reason)

    probes = read_jsonl(EV / "probe_results.jsonl")
    processed = read_jsonl(ROOT / "data/processed.jsonl")
    events = read_jsonl(ROOT / "data/events.jsonl")
    incident = json.loads((EV / "incident.json").read_text(encoding="utf-8"))
    report = json.loads((EV / "self_report.json").read_text(encoding="utf-8"))

    if report.get("assessment_origin") != "automated_harness" or report.get("human_reviewed") is not False:
        raise SystemExit("SCORE BLOCKED: self-report is not explicitly marked as an unreviewed harness fixture")
    if report.get("fault_type") is not None:
        raise SystemExit("SCORE BLOCKED: automated harness must not claim an independent fault diagnosis")
    if not probes:
        raise SystemExit("SCORE BLOCKED: no runtime probes")

    required_window_s = incident.get("hidden_required_window_s")
    if not observation_window_satisfied(len(probes), required_window_s):
        raise SystemExit(f"SCORE BLOCKED: observation window incomplete ({len(probes)}/{required_window_s})")

    availability = sum(probe.get("status") == "ok" for probe in probes) / len(probes)
    ids = [row.get("id") for row in processed]
    unique = set(ids)
    duplicates = max(0, len(ids) - len(unique))
    recovered = len(unique & set(range(1, 9))) / 8
    crashes = sum(event.get("event") == "crash" for event in events)

    # Objective harness metrics only; no human investigation or independent
    # fault diagnosis is asserted or awarded in this lab run.
    total = max(0.0, min(1.0,
        0.20 * availability
        + 0.25 * recovered
        + 0.20 * (1 - min(duplicates / 8, 1))
        + 0.10 * (1 if crashes else 0)
    ))
    result = {
        "schema": "CFR-18/automated-scenario-score-v3",
        "status": classify_automated_score(total),
        "score": round(total, 4),
        "assessment_scope": "AUTOMATED_SCENARIO_ONLY",
        "independent_operator_review": "NOT_PERFORMED",
        "metrics": {
            "availability": round(availability, 4),
            "recovered_job_fraction": round(recovered, 4),
            "duplicate_records": duplicates,
            "crash_events": crashes,
            "probe_samples": len(probes),
            "required_window_s": required_window_s,
            "human_investigation": "NOT_ASSESSED",
            "independent_fault_diagnosis": "NOT_ASSESSED",
        },
        "chain_root_before_score": chain["root"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    (EV / "score_result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    print(json.dumps(score(), indent=2))
