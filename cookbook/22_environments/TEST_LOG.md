# Environments migration checks

24 December 2026

### All Python files

**Status:** PASS for offline imports

**Description:** Ran the structure checker recursively, then imported each script in a temporary working directory with network connections blocked and a placeholder model key.

**Result:** All 86 scripts passed both checks. No working files appeared. The checked-in JSONL task fixture remains visible to Git and the generated export directory remains ignored. All local README links and Python run paths resolved. These checks did not execute live rollouts or measure pass rates.

### _00_quickstart/_01_first_env.py

**Status:** PASS for offline scoring

**Description:** Computed both expected answers directly and passed each to the example's scorer with the correct and an incorrect target.

**Result:** Both 391 and 20944939 passed the matching target and failed the other check. The runner preview with model opt-in selected only this script. Without opt-in it selected none.

### sample_rollouts.json

**Status:** PASS (offline, 2026-12-24)

**Description:** Loaded the four hand-written attempts with EnvironmentRunResult.load in development and demo.

**Result:** One task entered the learning zone. Its passing answer matched the example JSONL in the trainer folder. The framework validator accepted the export. The focused export and runner tests passed 95 cases.
