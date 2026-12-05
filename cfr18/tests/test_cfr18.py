from ci.adaptive_window import observation_window_satisfied, required_window
from ci.gen_incident import mutation
from ci.evidence_vault import canon
from ci.score import classify_automated_score
import json

def test_window_deterministic_and_adaptive():
    assert required_window(12345, 0) == required_window(12345, 0)
    assert required_window(12345, 3600) >= required_window(12345, 1800)
    assert required_window(12345, 10000) <= 300

def test_mutation_deterministic():
    assert mutation(12345) == mutation(12345)
    assert mutation(1)["variant"] in {"double_process", "silent_loss", "reactivation"}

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
    import pytest
    for value in (-0.1, 1.1, True, "0.9"):
        with pytest.raises(ValueError):
            classify_automated_score(value)
