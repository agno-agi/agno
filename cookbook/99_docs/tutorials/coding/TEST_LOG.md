# Tutorial checks

## 25 December 2026

Both development and demo interpreters ran these checks from temporary working directories with network guards and simulated OpenAI requests. Imports made no data directories or service calls. No external services were contacted.

### coding_agent.py

**Status:** PASS (offline)

**Description:** Ran [preview and interactive controls](README.md) with synthetic model tool calls. The test intercepted the child command, checked its arguments and ran only the exact handwritten fixture in the guarded process.

**Result:** Read and edit calls stayed inside the project. Outside paths were rejected. Preview, noninteractive review, decline and missing edits ran no tests. Approval passed both fixture tests. Temporary projects were removed. No model-generated code was executed and the actual child process was not started.

---
