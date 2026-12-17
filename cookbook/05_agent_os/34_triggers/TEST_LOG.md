# Test Log: 34_triggers

### github_issues.py --check (2026-12-14)

**Status:** PASS

**Description:** Sends five signed deliveries in process to an AgentOS with one trigger on `issues.opened` that continues on `issue_comment.created`: a new issue from a member, a redelivery of it, a member's comment on that issue, a comment on an issue the trigger never saw, and a new issue from someone outside the repository. The agent runs on `gpt-5.6-luna` with no tools.

**Result:** The new issue returned 202 with the trigger `started`, and the run wrote a triage that classed the issue as a bug and asked for the missing details. The redelivery returned the same run id with `"duplicate": true`. The comment returned `continued` with the same session id, and the second run answered using the first turn. The comment on the other issue and the outside sender returned `ignored` with their reasons. Two runs in total.

---

### The event log, through github_issues.py --check and the unit tests (2026-12-14)

**Status:** PASS

**Description:** Reran `github_issues.py --check` after each event a trigger is asked about became a record in `agno_trigger_events`. The storage methods were also exercised directly on SQLite and PostgreSQL, sync and async, the PostgreSQL ones in a throwaway schema that was dropped afterwards.

**Result:** Every answer carried an `event_id`; the redelivery returned the first event's id and run. In the unit tests a redelivery sent to a second process on the same database started no second run, `GET /triggers/events` listed a started and an ignored event with the ignored one's content left out, and a replay started a new run in the same session as a new event naming the first. On all four adapters a second insert of the same delivery for the same trigger was refused as a unique violation.

---

### schedule.py, loaded and started without serving (2026-12-14)

**Status:** PASS

**Description:** Imported the cookbook and ran the app's startup in process, then read the schedules table.

**Result:** The scheduler was on, and one schedule was stored: `daily-digest`, `0 9 * * 1-5`, `Europe/London`, endpoint `/agents/digest-writer/runs`, managed by `trigger:schedule-triggers`, enabled. Not waited on until a run fired.

---

### slack_messages.py --check (2026-12-14)

**Status:** PASS

**Description:** Sends five signed Slack events in process to an AgentOS with a `Slack()` that serves no agent and one trigger on `message` in one channel that continues on `message.reply`: a new message, a reply in its thread, a message in another channel, a reply in a thread the trigger never saw, and another app's message. The bot's `auth.test` is answered locally. The agent runs on `gpt-5.6-luna` with no tools. Run with `.venv/bin/python`; the demo environment did not have the Slack packages.

**Result:** The message started a run that rated the report high severity and asked for what was missing. The reply started a second run in the same session, which used the first turn. The other three events started nothing. Two runs in one session.

---

### slack_events.py --check (2026-12-14)

**Status:** PASS

**Description:** Sends four signed Slack events in process to an AgentOS with a `Slack()` that serves no agent and three triggers: a thumbsup reaction, a rotating_light reaction, a mention of the bot, and someone joining a channel. The bot's `auth.test` and the read of the reacted message are answered locally. The agents run on `gpt-5.6-luna` with no tools. Run with `.venv/bin/python`.

**Result:** The rotating_light reaction started Escalator, which was given the reacted message ("Payments are failing for every EU card.") and named who should look at it. The mention started Helper, which answered the question. The join started Greeter, which wrote a welcome. The thumbsup reaction started nothing. One run each.

---

### slack_messages.py and slack_events.py, served for a real Slack app

**Status:** NOT RUN

**Description:** Serving for a Slack app through ngrok, posting in the channel and replying in the thread, with the agent answering through `SlackTools`.

**Result:** Not run yet.

---

### github_issues.py, served for a real repository webhook

**Status:** NOT RUN

**Description:** Serving for a real repository through ngrok, opening an issue and replying on it.

**Result:** Not run yet.

---

### github_issues.py --check, with continue_input (2026-12-16)

**Status:** PASS

**Description:** Reran the check after a continued event got its own instruction in place of the trigger's `input`.

**Result:** The comment was answered as a follow-up ("This remains a bug affecting version 3.2 with PostgreSQL") in the session of the first run. At start, AgentOS warned that `continue_on` without a durable queue does not make a comment wait for the earlier run. The redelivery and the ignored events behaved as before.

---

### github_issues.py, slack_messages.py and slack_events.py --check, with continue_on in on() (2026-12-17)

**Status:** PASS

**Description:** Reran the three in-process checks after `continue_on` moved from `Trigger(...)` into the source's `on(...)`. The agents ran on `gpt-5.6-luna`. No real GitHub or Slack delivery was sent.

**Result:** The GitHub comment and the Slack thread reply each continued the first run's session, two runs in one session. A comment on an issue and a reply in a thread the trigger never started began nothing. The flagged message, the mention and the join started one run each.

---
