# Independent provenance verification trust boundary

The independent workflow consumes evidence from one completed GitHub Actions run. Its trust chain must bind the run to the source repository, workflow identity, commit, event type, pull request identity, run ID and attempt.

Verifier source is checked out at the exact tested source commit. The helpers validate untrusted event fields and the downloaded Sigstore bundle; they do not execute files from the evidence artifact. The Cosign signature and certificate chain are verified before the Run Invocation URI helper processes the authenticated bundle.

The workflow has read-only GitHub permissions. A successful unit test or workflow syntax check is not sufficient proof of production readiness; the independent workflow must complete against a real signed artifact.
