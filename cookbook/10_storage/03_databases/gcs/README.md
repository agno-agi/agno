# Google Cloud Storage

Install `google-cloud-storage`. Set `STORAGE_GCS_BUCKET` to an existing test bucket. Use Application Default Credentials with permission to read and write objects. The example creates JSON blobs under `cookbook/sessions/<session_id>/` and can incur storage charges. A second agent reads the same session within this execution.

For the agent and team, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The two-step workflow needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/gcs/gcs_json_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [gcs_json_for_agent.py](gcs_json_for_agent.py) — Recall a travel plan across two calls and read its session from Google Cloud Storage.
- [gcs_json_for_team.py](gcs_json_for_team.py) — Save a structured team briefing in Google Cloud Storage and read the session back.
- [gcs_json_for_workflow.py](gcs_json_for_workflow.py) — Run a two-step content planner and read the workflow session from Google Cloud Storage.

To test against a local [GCS emulator](https://github.com/fsouza/fake-gcs-server), configure `STORAGE_EMULATOR_HOST` and pre-create the test bucket in the emulator. This only redirects storage. The agent and team still call OpenAI.
