# Independent provenance verification trust boundary

The independent workflow consumes evidence from one completed GitHub Actions run. Its trust chain must bind the run to the source repository, workflow identity, commit, event type, pull-request identity, run ID and attempt.

## Trusted code deployment

The `workflow_run` event executes in the default-branch context and may have access to privileged repository tokens and secrets. It must never check out or execute helper code from the untrusted source PR's `head_sha`.

The independent workflow checks out verifier code at `${{ github.sha }}`, the exact default-branch commit captured when the `workflow_run` job starts. It must not use a floating `main` ref or the source PR's `head_sha`. This pins the helper code to the trusted default-branch revision for that workflow execution and avoids a ref-movement race. This PR adds the helper modules and the workflow change together. While the PR remains open, the existing workflow on `main` continues to run; after the reviewed change is merged, both the workflow and verifier helpers are present on `main`.

Verifier helpers validate untrusted workflow-event fields and the downloaded Sigstore bundle. They do not execute files from the evidence artifact. Cosign must verify the signature and certificate chain before the Run Invocation URI helper processes the authenticated bundle.

The Run Invocation helper accepts the Sigstore v0.3 `verificationMaterial.certificate.rawBytes` representation and rejects an alternative or simultaneous `x509CertificateChain` representation rather than guessing which certificate should be trusted.

## Permissions and validation

The workflow has read-only GitHub permissions (`actions: read`, `contents: read`). Static contract tests and the normal PR CI validate the proposed files; after merge, the default-branch `workflow_run` job must pass against a real signed artifact before claiming independent provenance verification is operational.

A successful unit test or workflow syntax check is not sufficient proof of production readiness.
