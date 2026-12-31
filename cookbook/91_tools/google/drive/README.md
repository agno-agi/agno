# Google Drive

Follow the [Google setup](../README.md#setup) with a test account. All examples read from Drive. The [spreadsheet search](recent_spreadsheets.py) sends metadata to OpenAI. The other examples print results locally by default.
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

## Connect a test account

Review permissions before connecting to a service. Examples using OpenAI need `OPENAI_API_KEY` and send tool results to the model. Model calls can incur charges.

### [Google Drive](recent_spreadsheets.py)

Find the five most recently edited spreadsheets by their metadata. Enable the Drive API. Use `GOOGLE_SERVICE_ACCOUNT_FILE` with access to sample files, or put OAuth client credentials in `~/.agno-google/credentials.json`. Interactive consent can cache `drive-token.json` there. Keep credential and token files private. Only `search_files` is exposed. Check the modification dates, then change the MIME type to `application/vnd.google-apps.document` to find documents.

```bash
uv pip install agno openai google-api-python-client google-auth-httplib2 google-auth-oauthlib
python cookbook/91_tools/google/drive/recent_spreadsheets.py
```
