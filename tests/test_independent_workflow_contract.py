from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "provenance-independent.yml"


def test_independent_verifier_checks_out_protected_main_before_artifact_download():
    text = WORKFLOW.read_text(encoding="utf-8")
    checkout = text.index("      - name: Checkout trusted verifier at event-pinned default-branch SHA")
    download = text.index("      - name: Download evidence artifact from exact completed run")
    assert checkout < download
    assert "ref: ${{ github.sha }}" in text
    assert "persist-credentials: false" in text
    assert "ref: main" not in text
    assert "ref: ${{ github.event.workflow_run.head_sha }}" not in text


def test_independent_verifier_resolves_event_identity_before_download():
    text = WORKFLOW.read_text(encoding="utf-8")
    resolve = text.index("python tools/provenance_identity.py")
    download = text.index("      - name: Download evidence artifact from exact completed run")
    assert resolve < download


def test_independent_verifier_checks_run_attempt_and_certificate_invocation():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert 'grep -qx "run_attempt=$EXPECTED_RUN_ATTEMPT"' in text
    assert "python tools/verify_run_invocation.py" in text
    assert text.index("cosign verify-blob") < text.index("python tools/verify_run_invocation.py")


def test_independent_verifier_is_read_only():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "actions: read" in text
    assert "contents: read" in text
    assert "contents: write" not in text


def test_independent_workflow_only_accepts_direct_main_runs():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "github.event.workflow_run.event == 'push'" in text
    assert "github.event.workflow_run.event == 'workflow_dispatch'" in text
    assert "github.event.workflow_run.head_branch == 'main'" in text
    assert "event == 'pull_request'" not in text


def test_source_evidence_records_run_attempt_before_signing():
    verify_workflow = ROOT / ".github" / "workflows" / "verify.yml"
    text = verify_workflow.read_text(encoding="utf-8")
    run_attempt = text.index('echo "run_attempt=${GITHUB_RUN_ATTEMPT}"')
    anchor = text.index("python tools/provenance_anchor.py build")
    assert run_attempt < anchor
