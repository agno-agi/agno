# Gmail

Follow the [Google setup](../README.md#setup) and run this from the repository root.

```bash
python cookbook/91_tools/google/gmail/basic.py
```

The Gmail toolkit fetches unread messages locally with read-only access. The script prints up to five subjects, with a placeholder for missing subjects. Use a test account. The temporary OAuth token is discarded when the lookup finishes.

To group subjects by topic, install `openai`, set `OPENAI_API_KEY` and add `--summarize`. Only subjects are sent to OpenAI. Model calls can incur charges.

## Work with test threads

Follow the [Google setup](../README.md#setup) with a test account. Each example below reads Google data and uses OpenAI.
Saving a draft requires both the flag and a confirmation. Pick the same test account for both prompts. Drafts persist until you edit or discard them. Only share permitted data with OpenAI and set `OPENAI_API_KEY` for model calls, which can incur charges.

| Example | What to try |
| --- | --- |
| [Extract action items](action_items.py) | Sends the subjects, senders, dates and bodies from one thread matching `subject:project` to OpenAI. Compare each action with its source quote. |
| [Make a daily digest](daily_digest.py) | Send subjects, senders and up to 1,500 body characters per message to OpenAI for the first ten results. Gmail interprets the date query. |
| [Preview a Gmail reply](draft_reply.py) | Look up one project update. OpenAI receives the message bodies in the selected thread. Use `--save` and type SAVE to create one unsent draft. Select the same test account at both prompts. Check the recipient and threading in Gmail. |
| [Track unanswered messages](followup_tracker.py) | Check up to five recent sent threads. OpenAI receives the last body of the first overdue thread. Only the first address is used. Use `--save` and type SAVE to create one unsent draft. Select the same test account at both prompts. Check the recipient and threading in Gmail. |
| [Remember a triage preference](inbox_triage.py) | OpenAI receives a style preference and up to five unread subjects. Learning runs across two sessions. The temporary SQLite file disappears after the script finishes. |

Run from the repository root after setting any variables listed above.

```bash
python cookbook/91_tools/google/gmail/daily_digest.py
```
