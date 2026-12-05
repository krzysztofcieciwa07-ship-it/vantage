# Trusted provenance verifier runtime

The independent provenance workflow checks out its trusted verifier implementation at the exact default-branch commit captured in the `workflow_run` context (`github.sha`), not at a floating branch ref. The helper modules `provenance_identity.py` and `verify_run_invocation.py` must therefore exist on `main` before this workflow can execute successfully. Keep those reviewed verifier modules on the protected default branch; do not make the independent verifier import code from the untrusted source artifact or candidate branch.

The workflow event is treated as untrusted input and validated against repository, workflow identity, completed/successful run, commit, event type, PR linkage, run ID and attempt. The Sigstore Run Invocation URI check is executed only after `cosign verify-blob` authenticates the same bundle.

Independent provenance is accepted only for successful `push` or `workflow_dispatch` runs from the repository's `main` branch. Pull-request runs are intentionally skipped because a PR can alter its own workflow definition; their CI is candidate validation, not independent provenance acceptance.
