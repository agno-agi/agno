# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/run_params

## 25 December 2026 · Run parameters

Offline verification in development and demo used isolated temporary directories, keyless imports and blocked network access. Model examples used scripted OpenAI Responses transports. Each surfaced a simulated provider failure. No live model behavior was tested.

### metadata_resolution.py

**Status:** PASS

**Description:** Compare workflow, session and run metadata with a local report step.

**Result:** The tier changed from free to premium, enterprise and trial. The returning session supplied the region throughout.

---

### workflow_all_params.py

**Status:** PASS

**Description:** Combine workflow metadata, dependencies and session state in one writing task.

**Result:** Both sync and async paths passed with and without overrides. Checked request settings and session context as well as printed metadata.

---

### workflow_dependencies.py

**Status:** PASS

**Description:** Override one dependency and keep the workflow’s default audience.

**Result:** Verified the default release and the overridden release, added feature and unchanged audience in the model requests.

---

## Earlier checks

Generated: 2026-03-10

### workflow_dependencies.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal). Tests dependency injection through workflows with add_dependencies_to_context.

**Result:** Both examples completed successfully. Example 1 showed workflow-level dependencies (database_url, api_version=v2). Example 2 showed merged dependencies with call-site winning on conflicts (api_version=v3) and new keys added (feature_flag=new_ui).

---

### workflow_all_params.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal). Tests all run-level params together in a content creation pipeline.

**Result:** All three examples completed successfully. Example 1 used workflow defaults (tone=professional, audience=developers). Example 2 overrode dependencies at call-site (tone=casual, audience=beginners) with merged metadata. Example 3 ran async.

---
