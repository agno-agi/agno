# Google tools

## Quick start

After [setup](#setup), run either read-only example from the repository root.

```bash
python cookbook/91_tools/google/gmail/basic.py
python cookbook/91_tools/google/calendar/upcoming_events.py
```

[Gmail](gmail/basic.py) prints up to five unread subjects. [Calendar](calendar/upcoming_events.py) prints up to five upcoming events. Both read the records locally. To group the results with OpenAI, install `openai`, set `OPENAI_API_KEY` and add `--summarize`. This sends subjects or event titles and start times to the model and can incur charges.

## Setup

### 1. Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a new project (or select an existing one)
3. Note the **Project ID** from the project dropdown

### 2. Enable APIs

Go to **APIs & Services > Enable APIs and Services** and enable:

| Toolkit | API to Enable |
|---------|--------------|
| `GoogleCalendarTools` | Google Calendar API |
| `GmailTools` | Gmail API |
| `GoogleDriveTools` | Google Drive API |
| `GoogleSheetsTools` | Google Sheets API |
| `GoogleSlidesTools` | Google Slides API + Google Drive API |

### 3. Create OAuth Credentials

1. Go to **APIs & Services > Credentials**
2. Click **Create Credentials > OAuth client ID**
3. Complete the OAuth consent screen setup
4. Application type: **Desktop app**
5. Save the **Client ID** and **Client Secret**
6. Go to **APIs & Services > OAuth consent screen > Test users** and add your Google account

### 4. Set Environment Variables

```bash
export GOOGLE_CLIENT_ID=your_client_id
export GOOGLE_CLIENT_SECRET=your_client_secret
export GOOGLE_PROJECT_ID=your_project_id
```

### 5. Install Dependencies

```bash
uv pip install agno google-api-python-client google-auth-httplib2 google-auth-oauthlib tzdata
```

Use a test account. These examples store desktop OAuth tokens in temporary directories. Expect a new consent prompt on each run. A `credentials.json` file in your working directory takes precedence over the desktop environment variables. Unset service account variables when using desktop credentials.

Install `openai` and set `OPENAI_API_KEY` for the examples marked as using OpenAI. Use only data you have permission to share. Model calls can incur charges. Check the folder guides below for data sent and required variables.

With no write flags, each example reads from Google or prints a local preview. For a new file or event, use `--create` and type CREATE at the prompt. The Gmail draft examples use `--save` and SAVE. They never send mail. Use the same account if asked for consent twice. Created items persist even if a later step fails.

### Service Account Authentication

For server/bot deployments with no browser:

1. Create a service account at **IAM & Admin > Service Accounts**
2. Download the JSON key file
3. For Gmail or accessing another user's calendar, configure **domain-wide delegation** in Google Workspace Admin Console
4. Set environment variables:

```bash
export GOOGLE_SERVICE_ACCOUNT_FILE=/path/to/service-account-key.json
export GOOGLE_DELEGATED_USER=user@yourdomain.com  # required for Gmail, optional for Calendar/Slides
```

## Cookbooks

### [Calendar](calendar/README.md)

- [daily_briefing.py](calendar/daily_briefing.py)
- [event_creator.py](calendar/event_creator.py)
- [meeting_scheduler.py](calendar/meeting_scheduler.py)

### [Drive](drive/README.md)

- [basic.py](drive/basic.py)
- [document_reader.py](drive/document_reader.py)
- [file_search.py](drive/file_search.py)
- [folder_organizer.py](drive/folder_organizer.py)
- [shared_drive_search.py](drive/shared_drive_search.py)

### [Gmail](gmail/README.md)

- [action_items.py](gmail/action_items.py)
- [basic.py](gmail/basic.py)
- [daily_digest.py](gmail/daily_digest.py)
- [draft_reply.py](gmail/draft_reply.py)
- [followup_tracker.py](gmail/followup_tracker.py)
- [inbox_triage.py](gmail/inbox_triage.py)

### [Sheets](sheets/README.md)

- [action_tracker.py](sheets/action_tracker.py)
- [sales_pipeline.py](sheets/sales_pipeline.py)

### [Slides](slides/README.md)

- [basic.py](slides/basic.py)
- [content_reader.py](slides/content_reader.py)
- [media_slides.py](slides/media_slides.py)
- [presentation_builder.py](slides/presentation_builder.py)

### [Workspace](workspace/README.md)

- [document_workflow.py](workspace/document_workflow.py)
- [meeting_prep.py](workspace/meeting_prep.py)
- [multi_toolkit.py](workspace/multi_toolkit.py)
- [service_account.py](workspace/service_account.py)
