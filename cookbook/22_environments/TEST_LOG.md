# Environment verification

## 28 December 2026

### [Quickstart](00_quickstart/TEST_LOG.md) and 28 topic sections

**Status:** PASS (offline)

**Description:** Used disposable working directories, disabled network access and simulated model responses in both development and demo interpreters. Ran the sample inspection without a model, checked saved results and replayed rollout, scoring, comparison, export and CI examples. Section logs link the scripts and their regular run commands.

**Result:** All 87 examples ran offline. All 89 Python files, including the two helpers, passed isolated imports in the demo environment. Six export paths preserved prior files on an empty selection. All three CI gates returned both expected exit statuses. The checks cover behavior with fixed responses. Live quality, price and the difficulty of each task on the current model remain unverified.

Run these checks from the repository root without a model key.

```bash
python cookbook/scripts/cookbook_runner.py cookbook/22_environments/00_quickstart --batch
python -m pytest -q cookbook/scripts/tests/test_environment_examples.py
```

The four checked-in inputs are unchanged. Generated datasets and baselines remain ignored. Earlier live results below and in the section logs used older model settings.

---

## Earlier migration checks

24 December 2026

### All Python files

**Status:** PASS for offline imports

**Description:** Ran the structure checker recursively, then imported each script in a temporary working directory with network connections blocked and a placeholder model key.

**Result:** All 86 scripts passed both checks. No working files appeared. The checked-in JSONL task fixture remains visible to Git and the generated export directory remains ignored. All local README links and Python run paths resolved. These checks did not execute live rollouts or measure pass rates.

### 00_quickstart/first_environment.py

**Status:** PASS for offline scoring

**Description:** Computed both expected answers directly and passed each to the example's scorer with the correct and an incorrect target.

**Result:** Both 391 and 20944939 passed the matching target and failed the other check. The runner preview with model opt-in selected only this script. Without opt-in it selected none.

### [data/sample_rollouts.json](data/sample_rollouts.json)

**Status:** PASS (offline, 2026-12-24)

**Description:** Loaded the four hand-written attempts with EnvironmentRunResult.load in development and demo.

**Result:** One task entered the learning zone. Its passing answer matched the example JSONL in the trainer folder. The framework validator accepted the export. The focused export and runner tests passed 95 cases.
