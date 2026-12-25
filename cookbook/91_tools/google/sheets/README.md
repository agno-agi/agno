# Google Sheets

Follow the [Google setup](../README.md#setup) with a test account. Each example below reads Google data and uses OpenAI.
A new spreadsheet requires both the flag and a confirmation. Use the same account for each consent prompt. A new sheet persists even if populating its rows fails. Only share permitted data with OpenAI and set `OPENAI_API_KEY` for model calls, which can incur charges.

| Example | What to try |
| --- | --- |
| [Track meeting actions](action_tracker.py) | Set `MEETING_NOTES_SHEET_ID` for a test sheet. A1:D20 goes to OpenAI. To write the reviewed rows, use `--create` and type CREATE. This makes a fresh Action Items spreadsheet. No existing cells are replaced. |
| [Forecast sales opportunities](sales_pipeline.py) | Set `SALES_PIPELINE_SHEET_ID` for a test spreadsheet. Use columns Deal, Stage, Amount and Probability (0–1). The first 25 rows go to OpenAI. Check model calculations against the source. |

Run from the repository root after setting any variables listed above.

```bash
python cookbook/91_tools/google/sheets/sales_pipeline.py
```
