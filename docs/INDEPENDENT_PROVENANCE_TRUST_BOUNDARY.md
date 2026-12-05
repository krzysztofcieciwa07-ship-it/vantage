# Independent provenance verification trust boundary

The independent workflow consumes evidence from one completed GitHub Actions run. Its trust chain must bind the run to the source repository, workflow identity, commit, eligible event type, run ID and attempt.

## Eligible source runs

The independent verifier deliberately accepts only successful `push` or `workflow_dispatch` runs whose source branch is `main` and whose source repository is this repository. It skips all pull-request workflow runs. A PR can modify its own workflow file while preserving the workflow ID, name and path; therefore a signed artifact from a PR run is not sufficient proof that the reviewed default-branch workflow produced it.

PR checks remain useful candidate validation, but independent provenance acceptance is performed only by a subsequent successful run from the default branch. The default branch must be protected by repository policy and reviewed before relying on this trust boundary; the current integration could not read the branch-protection settings.

Before downloading evidence, the workflow confirms that the source run's commit exists in the full history of the event-captured default-branch checkout and is an ancestor of that captured SHA. This rejects a source run that is no longer part of the current default-branch history.

The independent job also fails closed unless the runner reports `GITHUB_REF_PROTECTED=true`. GitHub defines this variable as true when branch protections or rulesets are configured for the triggering ref. This checks for the presence of a protection mechanism; it does not inspect whether the rules require independent reviews, passing checks, restricted updates or prevention of force-push. Those specific settings still require an administrator's review.

## What the verifier binds

The independent gate accepts evidence only when all of the following agree:

- the fixed Vantage Verify workflow ID, name and `.github/workflows/verify.yml` path;
- the intended repository and a completed, successful source workflow run;
- the exact source commit from a direct `push` or `workflow_dispatch` run on `main`;
- the certificate identity, GitHub Actions OIDC issuer and Fulcio Run Invocation URI;
- the run ID and attempt recorded in the source evidence and signed certificate;
- the evidence, replay and canonical provenance-anchor hashes;
- both required CI contexts are pinned to the GitHub Actions integration ID
  (15368), not accepted by context name alone.

The active-rules API does not expose all ruleset bypass-actor details to a
read-only verifier. The workflow therefore does not claim that bypass actors
have been independently inspected; an administrator must review that setting
and the effective protection configuration. The CODEOWNERS file must also
identify an independent reviewer/team rather than only the PR author.

The Fulcio Run Invocation URI is carried in X.509 extension `1.3.6.1.4.1.57264.1.21`. This parser reads it only after Cosign authenticates the same signed blob and bundle; it does not replace Cosign's signature, certificate-chain, issuer or transparency-log checks.

## Trusted code deployment

The `workflow_run` event executes in the default-branch context and may have access to privileged repository tokens and secrets. It must never check out or execute helper code from the untrusted source PR's `head_sha`.

The independent workflow checks out verifier code at `${{ github.sha }}`, the exact default-branch commit captured when the `workflow_run` job starts. It must not use a floating `main` ref or the source PR's `head_sha`. This pins the helper code to the trusted default-branch revision for that workflow execution and avoids a ref-movement race. This PR adds the helper modules and the workflow change together. While the PR remains open, the existing workflow on `main` continues to run; after the reviewed change is merged, both the workflow and verifier helpers are present on `main`.

Verifier helpers validate untrusted workflow-event fields and the downloaded Sigstore bundle. They do not execute files from the evidence artifact. Cosign must verify the signature and certificate chain before the Run Invocation URI helper processes the authenticated bundle.

The Run Invocation helper accepts the Sigstore v0.3 `verificationMaterial.certificate.rawBytes` representation and rejects an alternative or simultaneous `x509CertificateChain` representation rather than guessing which certificate should be trusted.

## Permissions and validation

The workflow has read-only GitHub permissions (`actions: read`, `contents: read`). Static contract tests and the normal PR CI validate the proposed files; after merge, the default-branch `workflow_run` job must pass against a real signed artifact before claiming independent provenance verification is operational.

A successful unit test or workflow syntax check is not sufficient proof of production readiness.
