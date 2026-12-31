# Read Google Workspace

Run from the repository root in the [demo environment](../README.md).
Install `openai` and set `OPENAI_API_KEY`. Use test accounts and content
you can send to OpenAI. Model requests can incur charges.

Enable the APIs for the services you use and install `google-api-python-client`, `google-auth-httplib2` and `google-auth-oauthlib`. For browser OAuth, set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_PROJECT_ID`. Run from a private directory or protect the local token files. Alternatively set `GOOGLE_SERVICE_ACCOUNT_FILE`, share a test Drive folder with the service account and configure domain-wide delegation and `GOOGLE_DELEGATED_USER` for Gmail and the user's calendar.

## Try a read-only task

```bash
.venvs/demo/bin/python cookbook/12_context/04_google_workspace/drive_document.py
.venvs/demo/bin/python cookbook/12_context/04_google_workspace/office_files.py
.venvs/demo/bin/python cookbook/12_context/04_google_workspace/gmail_draft.py
.venvs/demo/bin/python cookbook/12_context/04_google_workspace/calendar_event.py
.venvs/demo/bin/python cookbook/12_context/04_google_workspace/daily_briefing.py --task morning
```

| Example | What to look for |
| --- | --- |
| [Google Doc](drive_document.py) | A summary of the most recently edited document and a link. |
| [Office files](office_files.py) | A filename, summary and link. Install `python-docx`, `openpyxl` and `python-pptx`. |
| [Gmail](gmail_draft.py) | A summary of unread mail. |
| [Calendar](calendar_event.py) | The week's meetings and any conflicts. |
| [Daily briefing](daily_briefing.py) | Combine Calendar, Drive and Gmail. The default task is `meeting`. Try `--task follow-up` for a suggested reply. |

## Enable one write

All five scripts start read-only. The following flags affect the connected account.

- `gmail_draft.py --draft` gives the writer access to `create_draft_email`. Check the draft ID in Gmail.
- `calendar_event.py --schedule` enables `create_event`. Check the primary calendar for a planning session if a slot was free.
