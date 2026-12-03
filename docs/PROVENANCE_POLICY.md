# Vantage independent provenance policy

## What the verifier binds

The independent gate accepts evidence only when all of the following agree:

- the fixed Vantage Verify workflow ID and `.github/workflows/verify.yml` path;
- the intended repository and a successfully completed source workflow run;
- an exact source commit SHA and one unambiguous pull-request number, or a direct run on `main`;
- the Sigstore certificate identity, OIDC issuer, and Fulcio Run Invocation URI;
- the run ID and run attempt recorded in the source evidence;
- the evidence, replay, and canonical provenance-anchor hashes.

The Fulcio Run Invocation URI is carried in X.509 extension
`1.3.6.1.4.1.57264.1.21`. The parser only reads this value after Cosign
has authenticated the same signed blob and bundle. It does not replace
Cosign's certificate-chain, issuer, signature, or transparency-log checks.

## Trust boundary

The `workflow_run` verifier checks out its code from the default branch and
does not execute code from the completed pull request. Ambiguous source
metadata, unknown event types, wrong workflow IDs, mismatched hashes, or
missing run-attempt data result in failure.

This is an evidence-integrity control, not a production authorization,
deployment, payment, or execution gate. A passing result does not by itself
establish production readiness.
