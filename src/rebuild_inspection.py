"""Rebuild the Phase 1 and 2 inputs to the trust inspection together."""
import hashlib
import json
from pathlib import Path

from ingest import ROOT, ZIP_PATH

STAMP = ROOT / "results" / "inspection_inputs.json"
STEPS = ("ingest", "inspect_logical", "inspect_completeness", "inspect_identity", "inspect_metadata", "inspect_gaps")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs():
    # A register correction can leave the row count unchanged. Hash the actual inputs so we still
    # catch it.
    paths = [ZIP_PATH]
    paths += [ROOT / "docs/review" / f"{name}_readings.csv" for name in ("check", "gap", "term")]
    paths += [ROOT / "src" / f"{step}.py" for step in (*STEPS, "inspect_agreements")]
    return {str(path.relative_to(ROOT)): digest(path) for path in paths}


def snapshot(reports):
    return {"inputs": inputs(), "reports": {name: digest(ROOT / "results" / name) for name in reports}}


def verify(reports):
    # Only trust earlier reports if the inputs and the reports themselves still match the last
    # build.
    if not STAMP.exists() or json.loads(STAMP.read_text()) != snapshot(reports):
        raise SystemExit("Inspection inputs or reports changed. Run python src/rebuild_inspection.py first.")


def rebuild():
    # Remove the old stamp first. An interrupted run must never look like a successful refresh.
    from importlib import import_module
    from inspect_business_trust import EARLIER

    before = inputs()
    STAMP.unlink(missing_ok=True)
    for step in STEPS:
        import_module(step).main()
    state = snapshot(EARLIER)
    if state["inputs"] != before:
        raise SystemExit("Inputs changed during inspection. Run again.")
    STAMP.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    rebuild()
