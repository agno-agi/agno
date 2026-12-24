# Google Cloud Storage

Install `google-cloud-storage`. Set `STORAGE_GCS_BUCKET` to an existing test bucket. Use Application Default Credentials with permission to read and write objects. The example creates JSON blobs under `cookbook/sessions/<session_id>/` and can incur storage charges. A second agent reads the same session within this execution.

For this agent, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges.

Run from the repository root in the [demo environment](../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/gcs/gcs_json_for_agent.py
```

Look for Lisbon and the tram in the second reply, then two saved runs. Change the city in the first message and repeat.

## Examples

- [gcs_json_for_agent.py](gcs_json_for_agent.py) — Recall a travel plan across two calls and read its session from Google Cloud Storage.

To test against a local [GCS emulator](https://github.com/fsouza/fake-gcs-server), configure `STORAGE_EMULATOR_HOST` and pre-create the test bucket in the emulator. This only redirects storage. The agent still calls OpenAI.
