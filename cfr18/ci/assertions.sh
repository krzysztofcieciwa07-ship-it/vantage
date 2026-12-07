#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
python3 -m ci.evidence_vault verify
python3 -m ci.evidence_vault verify-bound
for f in evidence/incident.json evidence/manifest.json evidence/probe_results.jsonl evidence/self_report.json evidence/bash_history.txt data/events.jsonl data/processed.jsonl; do test -s "$f"; done
python3 - <<'PY'
import json
from pathlib import Path
from ci.adaptive_window import observation_window_satisfied
from ci.score import expected_job_ids

probes=[json.loads(x) for x in Path("evidence/probe_results.jsonl").read_text().splitlines() if x.strip()]
rows=[json.loads(x) for x in Path("data/processed.jsonl").read_text().splitlines() if x.strip()]
events=[json.loads(x) for x in Path("data/events.jsonl").read_text().splitlines() if x.strip()]
incident=json.loads(Path("evidence/incident.json").read_text())
required_window=incident.get("hidden_required_window_s")
expected_ids=expected_job_ids(incident.get("mutation", {}).get("queue_depth"))
assert observation_window_satisfied(len(probes), required_window), "observation window incomplete"
assert all(p.get("status")=="ok" for p in probes)
ids=[x.get("id") for x in rows]
assert all(type(job_id) is int for job_id in ids)
assert set(ids)==expected_ids and len(ids)==len(set(ids)), "queue recovery or deduplication incomplete"
assert any(e.get("event")=="crash" for e in events)
report=json.loads(Path("evidence/self_report.json").read_text())
assert report.get("assessment_origin") == "automated_harness"
assert report.get("human_reviewed") is False
assert report.get("fault_type") is None
history=Path("evidence/bash_history.txt").read_text()
assert history.startswith("AUTOMATED_HARNESS:")
print("ASSERTIONS_PASS")
PY
