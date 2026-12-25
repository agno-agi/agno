# Combine Google Workspace tools

Follow the [Google setup](../README.md#setup) with a test account. The service account example prints local results. The others use OpenAI.
No example in this folder changes Google data. Only share permitted data with OpenAI and set `OPENAI_API_KEY` for model calls, which can incur charges.

| Example | What to try |
| --- | --- |
| [Find and summarize a document](document_workflow.py) | OpenAI receives A1:D10 of the latest spreadsheet modified in the past week. With `--slides`, it receives the text of the most recently modified presentation from that window. Enable Drive and the selected API. |
| [Prepare for a meeting](meeting_prep.py) | Enable Calendar and Gmail. OpenAI receives meeting details, up to three guests and the last three body excerpts in one matching thread per guest. The example uses a seven-day search window. |
| [Combine Workspace tools](multi_toolkit.py) | Enable Calendar, Gmail and Drive. OpenAI receives up to five calendar titles, subjects and filenames each. One configuration registers all three read scopes before the first call. |
| [Use a delegated service account](service_account.py) | Set `GOOGLE_SERVICE_ACCOUNT_FILE` and `GOOGLE_DELEGATED_USER` with administrator-approved read-only Gmail and Calendar delegation. Prints subjects and titles locally. |

Run from the repository root after setting any variables listed above.

```bash
python cookbook/91_tools/google/workspace/multi_toolkit.py
```
