#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
USER_SEED=$(printenv USER_SEED 2>/dev/null || true)
if [ -z "$USER_SEED" ]; then USER_SEED=12345; fi
export USER_SEED
rm -rf data/* evidence/*.json evidence/*.jsonl evidence/.chain.jsonl evidence/bash_history.txt
mkdir -p data evidence
printf '%s\n' "AUTOMATED_HARNESS: scripted scenario; no independent operator shell history captured" > evidence/bash_history.txt
python3 -m ci.evidence_vault session-start
python3 -m ci.gen_incident --seed "$USER_SEED" >/tmp/cfr18-incident.json

# Use only bounded, validated values from the generated incident. The current
# worker implements double_process; other generated variants must fail closed
# until their recovery behaviour has its own implementation and tests.
RUNTIME_PARAMETERS=$(python3 -m ci.runtime_parameters)
set -- $RUNTIME_PARAMETERS
[ "$#" -eq 3 ] || { echo "CFR18_RUNTIME_BLOCKED: invalid runtime parameter output"; exit 1; }
FAULT_VARIANT=$1
CRASH_AFTER_MS=$2
QUEUE_DEPTH=$3
export FAULT_VARIANT CRASH_AFTER_MS QUEUE_DEPTH

python3 -m ci.evidence_vault append system_detected --data "{\"source\":\"live_forensic_harness\",\"variant\":\"$FAULT_VARIANT\",\"kill_delay_ms\":$CRASH_AFTER_MS,\"queue_depth\":$QUEUE_DEPTH}"
docker compose down -v --remove-orphans >/dev/null 2>&1 || true
docker compose up -d --build
trap 'docker compose down -v --remove-orphans' EXIT
until curl -fsS http://localhost:8098/health >/dev/null; do sleep 1; done
for i in $(seq 1 "$QUEUE_DEPTH"); do
  curl -fsS -X POST http://localhost:8098/enqueue -H 'content-type: application/json' -d "{\"id\":$i}" >/dev/null
done

# Wait for the configured fault to occur; do not infer a crash from a fixed sleep.
CRASH_WAIT=$(( (CRASH_AFTER_MS + 999) / 1000 + 10 ))
for i in $(seq 1 "$CRASH_WAIT"); do
  if grep -q '"event": "crash"' data/events.jsonl; then break; fi
  sleep 1
done
grep -q '"event": "crash"' data/events.jsonl
docker compose stop worker >/dev/null 2>&1 || true

# Recovery uses the generated delay and idempotent restart against the full queue.
DEDUP=1 CRASH_ONCE=0 docker compose up -d worker
RECOVERY_WAIT=$(( (QUEUE_DEPTH * CRASH_AFTER_MS + 999) / 1000 + 30 ))
for i in $(seq 1 "$RECOVERY_WAIT"); do
  [ -f data/processed.jsonl ] && [ "$(wc -l < data/processed.jsonl)" -ge "$QUEUE_DEPTH" ] && break
  sleep 1
done

QUEUE_DEPTH="$QUEUE_DEPTH" python3 - <<'PY'
import json
import os
from pathlib import Path

expected_count = int(os.environ["QUEUE_DEPTH"])
expected_ids = set(range(1, expected_count + 1))
rows = [json.loads(x) for x in Path("data/processed.jsonl").read_text().splitlines()]
ids = [row.get("id") for row in rows]
assert all(type(job_id) is int for job_id in ids)
assert set(ids) == expected_ids and len(ids) == len(set(ids)), (
    f"recovery mismatch: recovered={len(set(ids))}/{expected_count}, "
    f"duplicates={len(ids) - len(set(ids))}"
)
events = [json.loads(x) for x in Path("data/events.jsonl").read_text().splitlines()]
assert any(event.get("event") == "crash" for event in events)
PY

python3 - <<'PY'
import json
from datetime import datetime, timezone
from pathlib import Path
report = {
    "assessment_origin": "automated_harness",
    "human_reviewed": False,
    "fault_type": None,
    "root_cause": "not assessed by an independent operator",
    "reported_at": datetime.now(timezone.utc).isoformat(),
}
Path("evidence/self_report.json").write_text(json.dumps(report, indent=2) + "\n")
PY

DURATION=$(python3 - <<'PY'
import json
from pathlib import Path
incident = json.loads(Path("evidence/incident.json").read_text(encoding="utf-8"))
required = incident.get("hidden_required_window_s")
if type(required) is not int or required < 1:
    raise SystemExit("INVALID_REQUIRED_OBSERVATION_WINDOW")
print(required)
PY
)
DURATION="$DURATION" sh scripts/probe.sh
python3 -m ci.evidence_vault snapshot evidence/incident.json evidence/manifest.json evidence/probe_results.jsonl evidence/self_report.json evidence/bash_history.txt data/events.jsonl data/processed.jsonl
cp evidence/probe_results.jsonl /tmp/cfr18-probe.bak
printf '\n{"tampered":true}' >> evidence/probe_results.jsonl
if python3 -m ci.evidence_vault verify-bound >/dev/null 2>&1; then echo "EVIDENCE_FILE_TAMPER_GATE: FAIL"; exit 1; fi
mv /tmp/cfr18-probe.bak evidence/probe_results.jsonl
python3 -m ci.evidence_vault verify-bound
python3 -m ci.score
python3 -m ci.evidence_vault verify
echo LIVE_FORENSIC_PASS
