from pathlib import Path


def test_cfr18_base_sha_fallback_uses_valid_github_expression_literal():
    workflow = Path(".github/workflows/cfr18.yml").read_text(encoding="utf-8")
    assert "BASE_SHA: ${{ github.event.pull_request.base.sha || '' }}" in workflow
    assert 'BASE_SHA: ${{ github.event.pull_request.base.sha || "" }}' not in workflow


def test_cfr18_checks_out_and_asserts_exact_source_head_sha():
    workflow = Path(".github/workflows/cfr18.yml").read_text(encoding="utf-8")
    assert "ref: ${{ github.event.pull_request.head.sha || github.sha }}" in workflow
    assert "test \"$(git rev-parse HEAD)\" = \"$SOURCE_HEAD_SHA\"" in workflow


def test_cfr18_anchor_separates_source_base_and_workflow_event_shas():
    workflow = Path(".github/workflows/cfr18.yml").read_text(encoding="utf-8")
    assert '"commit": os.environ["SOURCE_HEAD_SHA"]' in workflow
    assert '"base_sha": os.environ["BASE_SHA"]' in workflow
    assert '"workflow_run_commit": os.environ["GITHUB_SHA"]' in workflow



def test_cfr18_anchor_binds_exact_run_attempt_and_certificate_invocation():
    workflow = Path(".github/workflows/cfr18.yml").read_text(encoding="utf-8")
    assert '"run_attempt": int(os.environ["GITHUB_RUN_ATTEMPT"])' in workflow
    signature_check = workflow.index("cosign verify-blob provenance/anchor.json")
    invocation_check = workflow.index("python ../tools/verify_run_invocation.py")
    mutation_check = workflow.index("cp provenance/anchor.json /tmp/anchor-mutated.json")
    assert signature_check < invocation_check < mutation_check
    assert '--run-id "$GITHUB_RUN_ID"' in workflow
    assert '--run-attempt "$GITHUB_RUN_ATTEMPT"' in workflow

def test_cfr18_anchor_uses_shared_canonical_required_evidence_validator():
    workflow = Path(".github/workflows/cfr18.yml").read_text(encoding="utf-8")
    helper = Path("cfr18/ci/required_evidence.py").read_text(encoding="utf-8")

    assert 'Path("evidence/bash_history.txt")' in workflow
    assert '.get("required_evidence")' in workflow
    assert "from ci.required_evidence import validate_required_evidence" in workflow
    assert "validate_required_evidence(" in workflow
    assert "CANONICAL_REQUIRED_EVIDENCE" in helper
    assert "REQUIRED_EVIDENCE_NOT_ANCHORED" in helper
    assert "INVALID_REQUIRED_EVIDENCE_MANIFEST" in helper


def test_cfr18_api_publishes_unauthenticated_enqueue_only_on_loopback():
    compose = Path("cfr18/docker-compose.yml").read_text(encoding="utf-8")
    assert 'ports: ["127.0.0.1:8098:8098"]' in compose
    assert 'ports: ["8098:8098"]' not in compose
