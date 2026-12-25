# Google Drive

Follow the [Google setup](../README.md#setup) with a test account. All examples read from Drive. By default they print results locally.
No example in this folder changes Google data. Only share permitted data with OpenAI and set `OPENAI_API_KEY` for model calls, which can incur charges.

| Example | What to try |
| --- | --- |
| [List recent Drive files](basic.py) | Add `--sheets` to list spreadsheets only. No uploads or downloads. |
| [Search Drive for PDFs](file_search.py) | Validate up to ten matches with Pydantic. A continuation token or incomplete search triggers a warning. |
| [Summarize the latest Google Doc](document_reader.py) | Export the most recently modified Google Doc as plain text. Only `--summarize` sends the excerpt to OpenAI. |
| [Browse Drive folders](folder_organizer.py) | Pass `--parent FOLDER_ID` to explore one of the folders listed. The example never moves files. |
| [Find policies in shared drives](shared_drive_search.py) | Compare an incomplete search with pagination. Shared drive files can have no individual owner. |

Run from the repository root after setting any variables listed above.

```bash
python cookbook/91_tools/google/drive/basic.py --sheets
```
