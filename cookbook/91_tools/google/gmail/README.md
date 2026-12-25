# Gmail

Follow the [Google setup](../README.md#setup) and run this from the repository root.

```bash
python cookbook/91_tools/google/gmail/basic.py
```

The Gmail toolkit fetches unread messages locally with read-only access. The script prints up to five subjects, with a placeholder for missing subjects. Use a test account. The temporary OAuth token is discarded when the lookup finishes.

To group subjects by topic, install `openai`, set `OPENAI_API_KEY` and add `--summarize`. Only subjects are sent to OpenAI. Model calls can incur charges. The other Gmail workflows can request broader permissions, including draft creation.
