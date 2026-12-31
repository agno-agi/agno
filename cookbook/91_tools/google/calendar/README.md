# Google Calendar

Follow the [Google setup](../README.md#setup) with a test account. The event creator defaults to local preview. The scheduler checks Calendar. The briefing needs OpenAI. The [upcoming events](upcoming_events.py) example prints up to five events locally unless you add `--summarize`.
Creating an event requires both the flag and a confirmation. Use the same account for each consent prompt. Created events persist. Only share permitted data with OpenAI and set `OPENAI_API_KEY` for model calls, which can incur charges.

| Example | What to try |
| --- | --- |
| [Plan today’s calendar](daily_briefing.py) | Review up to 30 events on the current local day. Titles, times and attendee counts go to OpenAI. Treat free time as an estimate. |
| [Preview a Calendar event](event_creator.py) | Preview next Tuesday at 2pm New York time. Add `--guest ADDRESS` for each guest with permission. Adding `--create` and typing CREATE adds the event and requests Meet. The script requests no email updates. Google may still notify guests. |
| [Find shared availability](meeting_scheduler.py) | Check your own calendar or add `--guest ADDRESS` for a permitted guest. Inspect up to three free slots among six candidates. `--create` and CREATE request the first slot with Meet and no email updates. Keep both consent prompts on the same test account. Availability may change and Google may notify guests. |

Run from the repository root after setting any variables listed above.

```bash
python cookbook/91_tools/google/calendar/upcoming_events.py
python cookbook/91_tools/google/calendar/event_creator.py
```
