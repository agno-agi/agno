# Verification

## 2026-12-28 · Offline runs

Each script imported in isolation and ran in development and demo with external connections blocked. Model responses and external integrations used local fixtures. Live trace delivery was not tested.

| Command from the repository root | Status | Result |
| --- | --- | --- |
| `python cookbook/24_observability/06_mlflow/mlflow_agent_os.py` | PASS | The loopback factory rejected missing settings. In-process HTTP checks rejected invalid credentials and returned the assistant with a valid key. |
| `python cookbook/24_observability/06_mlflow/mlflow_via_autolog.py` | PASS | Checked tracking URI, experiment and autolog setup before the order lookup. |
| `python cookbook/24_observability/06_mlflow/mlflow_via_openinference.py` | PASS | Both default and custom endpoints received the experiment 0 header and serialized spans in the local fixture. |
