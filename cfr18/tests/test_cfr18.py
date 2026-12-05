from ci.adaptive_window import observation_window_satisfied, required_window
from ci.gen_incident import mutation
from ci.evidence_vault import canon
from ci.runtime_parameters import resolve_runtime_parameters
from ci.score import classify_automated_score, expected_job_ids
from ci.required_evidence import validate_required_evidence
import json
from pathlib import Path
import pytest


def test_window_deterministic_and_adaptive():
    assert required_window(12345, 0) == required_window(12345, 0)
    assert required_window(12345, 3600) >= required_window(12345, 1800)
    assert required_window(12345, 10000) <= 300


def test_mutation_deterministic():
    assert mutation(12345) == mutation(12345)
    assert mutation(1)["variant"] in {"double_process", "silent_loss", "reactivation"}


def test_runtime_parameters_match_the_generated_incident():
    assert resolve_runtime_parameters({"mutation": mutation(12345)}) == (
        "double_process",
        1077,
        46,
    )


def test_unsupported_runtime_fault_variants_fail_closed():
    with pytest.raises(ValueError, match="unsupported CFR-18 runtime fault variant"):
        resolve_runtime_parameters({"mutation": mutation(1)})


def test_runtime_parameters_reject_malformed_or_unbounded_values():
    with pytest.raises(ValueError):
        resolve_runtime_parameters({"mutation": {"variant": "double_process", "kill_delay_ms": True, "queue_depth": 8}})
    with pytest.raises(ValueError):
        resolve_runtime_parameters({"mutation": {"variant": "double_process", "kill_delay_ms": 100, "queue_depth": 101}})


def test_dynamic_queue_depth_is_used_for_full_recovery_scoring():
    assert expected_job_ids(46) == set(range(1, 47))
    with pytest.raises(ValueError):
        expected_job_ids(True)
    with pytest.raises(ValueError):
        expected_job_ids(101)


def test_live_forensic_runner_uses_incident_runtime_parameters():
    script = (Path(__file__).resolve().parents[1] / "scripts" / "live_forensic.sh").read_text(encoding="utf-8")
    assert "python3 -m ci.runtime_parameters" in script
    assert "export FAULT_VARIANT CRASH_AFTER_MS QUEUE_DEPTH" in script
    assert 'seq 1 "$QUEUE_DEPTH"' in script
    assert "CRASH_AFTER_MS + 999" in script
    assert 'grep -q \'"event": "crash"\'' in script


def test_chain_canonicalization_is_stable():
    a={"b":2,"a":1}
    assert canon(a) == json.dumps(a,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()


def test_observation_window_requires_full_adaptive_threshold():
    required = required_window(12345, 0)
    assert required == 135
    assert observation_window_satisfied(required, required)
    assert not observation_window_satisfied(required - 1, required)
    assert not observation_window_satisfied(120, required)
    assert not observation_window_satisfied(True, required)
    assert not observation_window_satisfied(required, 0)


def test_automated_scenario_never_awards_independent_merit():
    assert classify_automated_score(0.99) == "PASS"
    assert classify_automated_score(0.60) == "PASS"
    assert classify_automated_score(0.59) == "FAIL"


def test_automated_score_rejects_invalid_values():
    for value in (-0.1, 1.1, True, "0.9"):
        with pytest.raises(ValueError):
            classify_automated_score(value)



CANONICAL_REQUIRED_EVIDENCE = [
    "incident.json",
    "manifest.json",
    "probe_results.jsonl",
    "self_report.json",
    "bash_history.txt",
]


def test_required_evidence_manifest_requires_canonical_nonempty_set():
    anchored = [f"evidence/{name}" for name in CANONICAL_REQUIRED_EVIDENCE]
    assert set(validate_required_evidence(CANONICAL_REQUIRED_EVIDENCE, anchored)) == set(anchored)


def test_required_evidence_manifest_rejects_empty_partial_duplicate_and_unsafe_names():
    invalid_manifests = [
        [],
        ["incident.json"],
        CANONICAL_REQUIRED_EVIDENCE + ["incident.json"],
        ["../anchor.json"],
        ["nested/manifest.json"],
        ["nested\\\\manifest.json"],
    ]
    for manifest in invalid_manifests:
        with pytest.raises(ValueError, match="INVALID_REQUIRED_EVIDENCE_MANIFEST"):
            validate_required_evidence(
                manifest,
                [f"evidence/{name}" for name in CANONICAL_REQUIRED_EVIDENCE],
            )


def test_required_evidence_manifest_rejects_unanchored_canonical_file():
    anchored = [f"evidence/{name}" for name in CANONICAL_REQUIRED_EVIDENCE[:-1]]
    with pytest.raises(ValueError, match="REQUIRED_EVIDENCE_NOT_ANCHORED"):
        validate_required_evidence(CANONICAL_REQUIRED_EVIDENCE, anchored)
