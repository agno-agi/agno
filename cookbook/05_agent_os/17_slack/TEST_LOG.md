# Test Log: 17_slack

## 28 December 2026 · Webhook verification

Ran the scripts with Uvicorn intercepted and test credentials. Sent URL verification challenges and invalid signatures to the local ASGI routes. No Slack workspace, model, CLI, database service or sandbox was contacted. These checks cover app construction and request verification only.

### claude_harness.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/claude_harness.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### codex_harness.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/codex_harness.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### hitl_confirmation.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/hitl_confirmation.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### hitl_external_execution.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/hitl_external_execution.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### hitl_incident_commander.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/hitl_incident_commander.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### hitl_user_input.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/hitl_user_input.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### multiple_bots.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/multiple_bots.py`

**Result:** Both /research and /analyst returned the signed challenge and rejected invalid signatures. Reusing a signing secret or token prevented startup.

---

### peer_agents.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/peer_agents.py`

**Result:** Verified challenges and rejected invalid signatures on /coordinator and /researcher. Reusing either credential prevented startup.

---

### sandbox_review.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/sandbox_review.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### slack_tools.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/slack_tools.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### streaming_ux.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/streaming_ux.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### team.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/team.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### thread_followups.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/thread_followups.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### thread_followups_decision_model.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/thread_followups_decision_model.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403. A credential-free import created no SQLite database. No decision model call.

---

### user_memory.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/user_memory.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

### workflow.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/17_slack/workflow.py`

**Result:** The /slack/events challenge succeeded. Invalid signatures on events and interactions returned 403.

---

## 25 December 2026 · Local HTTP checks

Ran in the demo and development environments with fresh temporary state. Invoked each script with Uvicorn startup intercepted, then exercised the FastAPI app in process. Outbound connections were blocked. Provider replies and external clients used fixtures.

### basic.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/17_slack/basic.py` with the setup in the README. Send a signed direct message and a follow-up with the same thread timestamp.

**Result:** The route rejected an invalid signature. The Slack SDK received simulated reply calls and the second model request retained context. Missing credentials stopped startup. No workspace connection.

---

## Earlier workspace checks

Tested on 2026-11-12 against a real Slack workspace, with a development Slack app
reached through a cloudflared tunnel, `slack_bolt` 1.30 and `slack_sdk` 3.43.

- Messages were posted by real Slack users through their user tokens and
  delivered by Slack to the running example. Replies were read back with the
  bot token, and each Slack API call's outcome was taken from the server's
  `slack_sdk` debug log.
- Each example was served unchanged and sent at least one real message in the
  agent view. The same interface code was also run in the assistant view, by
  switching the app's manifest and restoring it afterwards.
- No button press and no Stop was simulated against Slack. Rows marked "Live"
  were done by hand in the Slack client: clicks, Stop presses, renames and
  typed channel mentions. Slack shows Stop only in the agent view.
- Rows marked "test server" ran the same interface code from a small server
  that sets up the case no example covers. Rows marked "signed delivery" were
  posted to the server as events signed with the app's real signing secret;
  their replies still went through the real Slack Web API.
- Channel mentions in these runs came from a test app whose user-token posts
  carry a `bot_id`, so they were answered without streaming. A channel mention
  typed in the Slack client was answered in a thread under it, in both views.
- The web search backend returned no results during the runs, so the examples
  with web search were asked not to search.

### basic.py

**Status:** PASS

**Description:** A DM and a channel mention to the persistent Agent.

**Result:**
- The DM reply streamed, and the channel mention was answered once in its
  thread.
- Test server: `streaming=False` answered in a DM and a channel, in both views.
  A follow-up in a channel thread kept the thread's session, and a thread reply
  without a mention was ignored.
- Live, agent view: the Messages tab showed the default prompt, a question
  streamed with Slack's "is working" status and the thread got a title, Stop
  mid-answer ended the reply and the run was saved as cancelled, and a renamed
  thread kept its title after another message.
- Live, assistant view: a new thread showed the suggested prompt, a question
  streamed with its status, and a channel mention was answered in its thread.

---

### thread_followups.py

**Status:** PASS

**Description:** Untagged replies in a channel thread after the bot is mentioned in it.

**Result:**
- With thread follow-ups enabled, a local Super Agent using a live model and
  simulated Slack answered both picnic follow-ups. It called `skip_reply` for
  thanks, a reaction and two messages addressed to other people. Scripted tests
  verified one inference on a skip, no sibling tool execution, and no visible
  reply on either live delivery or replay from a saved queue result.
- Signed delivery: "My project is Cedar" with a mention, then an untagged "What
  is my project?" in the thread, was answered "Your project is *Cedar*."
- Test server, signed delivery: a tagged reply in the middle of a thread opened
  it to untagged replies, and so did a stored mid-thread mention and a bot post
  without a mention. An untagged reply in a thread found without the bot got no
  answer. The bot then posted in that thread, unseen by the cached answer, and an
  untagged reply was answered once that answer expired after a minute.

---

### thread_followups_decision_model.py

**Status:** PASS

**Description:** A decision model decides, before Super Agent runs, which untagged thread replies need an answer.

**Result:**
- Tested on 2026-12-16 with simulated Slack, not a real workspace: the example's
  own interface was handed message events and a fake Slack client, with live
  `OpenAIDecisions` (`gpt-6-luna`) and Super Agent on a live model.
- In a thread the bot had answered, an untagged "thanks!" and a message
  addressed to another member started no Super Agent run and posted nothing. An
  untagged "What is my project?" ran Super Agent, which answered "Cedar is your
  project."
- The reply question was also put to live `OpenAIDecisions` for 44 labelled
  thread snippets, three times each. At the 0.9 threshold the interface uses, no message
  that needed a reply was skipped (0 of 72), 57 of 60 that needed none were
  skipped, and nothing was refused. Median latency was 0.17s.
- Not tested: a real Slack workspace, or a durable queue.

---

### streaming_ux.py

**Status:** PASS

**Description:** A real DM to the streaming example, a shutdown mid-reply, and
the streaming paths it teaches on a test server.

**Result:**
- The reply streamed with its status line.
- Stopping the server mid-reply ended the message with "_Stopped._", and the
  server exited in 32 seconds.
- Test server: the status was set on every run and cleared on the non-streamed
  paths, in both views.
- Test server: an answer over 12,000 characters continued in a new message
  headed "_(continued)_", in both views (11,413 + 9,255 characters in the agent
  view).
- Test server: an answer that ran past Slack's 10-minute stream limit moved to
  a new message at about 9 minutes, in both views.
- Test server: two messages in one thread set the title once, in both views.
- Live: suggested prompts, a user's thread rename, and the Stop button were
  checked with `basic.py`, which runs the same interface code. In the agent
  view, `loading_messages` rotated and Slack drew its own "is working" in place
  of the status text; in the assistant view, Slack answered the Messages-tab
  prompt call with `not_agent_app` and the interface logged one warning.

---

### slack_tools.py

**Status:** PASS

**Description:** One real message to the `SlackTools` analyst in the agent view.

**Result:** The message was answered in its thread.

---

### user_memory.py

**Status:** PASS

**Description:** A fact told in one thread, then asked about in a new thread.

**Result:** The new thread's answer recalled the fact ("Helix"), so the memory
followed the user across threads.

---

### team.py

**Status:** PASS

**Description:** One real message to the support Team.

**Result:**
- The Team answered.
- Live: member steps showed as task cards. With the `search:read.*` scopes
  added, a channel mention and a DM searched Slack and returned linked results;
  without them Slack sent no `action_token`.
- Test server: when a member failed, the leader still answered and no error
  reply was posted, in both views.

---

### workflow.py

**Status:** PASS

**Description:** One real message to the research-then-writing Workflow.

**Result:**
- The Workflow answered.
- Live: the steps showed as task cards and the full brief arrived; Stop mid-run
  ended the steps as "stopped".
- Test server: a Workflow answered in a DM and a channel, and a paused Workflow
  posted its pause notice in both places, in both views.

---

### multiple_bots.py

**Status:** PASS

**Description:** One real message to each prefix, `/research` and `/analyst`.

**Result:** Both bots answered. Only one Slack app was available, so both
prefixes used that app's token; two separate Slack apps were not run.

---

### peer_agents.py

**Status:** PASS

**Description:** One real message to each prefix, `/coordinator` and
`/researcher`.

**Result:** Both answered. The bot-to-bot handoff needs two Slack apps and was
not run.

---

### hitl_confirmation.py

**Status:** PASS

**Description:** A request that calls the confirmation-required cancellation
tool.

**Result:**
- The run paused and Slack showed the Approve / Deny card.
- Live: Approve ran the tool and the run finished, in both views. Deny left the
  tool unrun and passed the typed reason to the run. Slack offers no Stop while
  the card waits. Signed delivery: an `agent_session_stopped` event for the
  waiting run cancelled it and froze the card to "Stopped".

---

### hitl_user_input.py

**Status:** PASS

**Description:** A request that files a ticket needing operator input.

**Result:** The run paused and Slack showed the input form. The submit click was
not part of the live session.

---

### hitl_external_execution.py

**Status:** PASS

**Description:** A request that calls the external-execution deploy tool.

**Result:** The run paused and Slack showed the external-execution card. The
click was not part of the live session.

---

### hitl_incident_commander.py

**Status:** PASS

**Description:** An incident report that starts the compound flow.

**Result:** The run paused on its first requirement and Slack showed the
feedback form. The click was not part of the live session.

---

### access_control.py

**Status:** PASS

**Description:** A message from the mapped operator; the same message from an
unmapped Slack user.

**Result:**
- The mapped user's message ran as the principal and paused on the approval
  card, in both views.
- The unmapped user got the private "not linked" notice and nothing ran, in
  both views.
- Test server: a mapped user whose principal lacks the run permission got
  "Not run: Permission required: ..." and nothing ran, while a mapped user with
  the role ran.
- The approver click was not part of the live session.

---

### claude_harness.py

**Status:** PASS

**Description:** A plain question; "Run python shipping.py and tell me what it
prints."; a decision made through the AgentOS API or UI.

**Result:**
- The plain question was answered, in both views.
- `python shipping.py` paused and Slack showed the Approve / Deny card, in both
  views. `ls -la` ran without a card, because Claude Code pre-approves
  read-only commands.
- Live: Approve on the `python shipping.py` card ran it and Claude Code
  reported its output, in both views.
- Known limitation (see README Limits): an approval decided through the
  AgentOS API or UI completes the run but does not post into the Slack thread.

---

### codex_harness.py

**Status:** PASS

**Description:** A plain question and a command that needs approval.

**Result:**
- With the Codex API-key login, the plain question was answered and the
  command paused on the Approve / Deny card, in both views.
- Live: Approve ran the command and Codex reported the result, in both views.
- With a ChatGPT login that was out of usage, Slack showed the Codex error.
- Known limitation (see README Limits): an approval decided through the
  AgentOS API or UI completes the run but does not post into the Slack thread.

---

### sandbox_review.py

**Status:** PASS

**Description:** The sandboxed Codex reviewer in `agno-sandbox:local` with
`approval_policy="untrusted"` on the durable queue; a decision made through
the AgentOS API or UI.

**Result:**
- A command paused and Slack showed the Approve / Deny card, in both views.
- Live: two cards approved in a row ran their commands in the container, and
  the review finished. A card whose arguments exceed Slack's 200-character card
  body lists the argument names, and the full values follow once below it.
- Known limitation (see README Limits): an approval decided through the
  AgentOS API or UI completes the run but does not post into the Slack thread.

---

### super_agent.py

**Status:** PASS

**Description:** A Task started from Slack; a restart after delivery; the server
killed mid-Task; a reply under another user's root message; two Tasks at once
(signed delivery).

**Result:**
- The Task's receipt ended the turn, and its result was posted once into the
  thread that started it, in both views.
- Live: the Task was queued, and its result was posted once into the same DM
  thread about 35 seconds later.
- After a restart, no second result was posted.
- With the server killed mid-Task, one outcome was posted after the restart
  (the run ended in an error, because the queue runs a Task at most once).
- A Task started from a reply under another user's root message posted its
  result there.
- Signed delivery: two Tasks started at once each posted into their own thread,
  and a SIGTERM or a SIGKILL mid-Task each delivered the outcome exactly once.

---

### authorize_senders.py

**Status:** PASS (startup only; not run against a live Slack workspace)

**Description:** Tested on 2026-11-25. Started with placeholder Slack credentials:
the app builds, Super Agent is mounted on Slack, and the roles `member` and
`platform` and the default role are stored. The message flow was not run against
Slack. It is covered by `libs/agno/tests/unit/os/interfaces/test_slack_authorize_senders.py`,
which handles real Slack message events against a real AgentOS with only Slack's
Web API faked.

**Result:** In those tests a first message creates the sender by their confirmed
email as a `member`; Super Agent answers a member with the private reply to ask
their admin for platform access; after an admin gives `platform` the next message
runs; a disabled user's next message is refused; the same person signed in on the
web is the same user. A live run against a Slack workspace is still to do.

---

### README.md (Generated views)

**Status:** PASS

**Description:** Tested on 2026-12-13. The generated views example in README.md
ran offline. The reply round-tripped through the Slack parser with all three
chart values and the three follow-up buttons. A signed test request with a
simulated Slack client verified the reply thread and session.

**Result:** The view and its choices render. This did not exercise a human
click.

---

### authorize_senders.py: decision audit

**Status:** PASS

**Description:** Tested on 2026-12-09 with `Authorization(audit=True)` on SQLite,
`gpt-5.6-luna` and two real Slack test users. Rows were read from
`agno_authz_decisions`. Test servers set up each case: `authorize_senders` with
test-only switches for a Slack or directory outage and a guest; `users=` listing
one user; a plain bot with none of `users=`, `default_role=` or
`authorize_senders`; Super Agent without a default role.

**Result:**
- Each refusal wrote one `access.denied` row on `SLACK /agents/assistant/runs`,
  required `agents:run`: Slack unreachable (actor the Slack member ID), a guest,
  a fail-closed directory outage and a disabled user (actor their email).
- An approver's click on a disabled owner's paused run was refused and wrote
  `access.denied` on `.../runs/{run_id}/continue`, with the approver as actor.
- A member `users=` does not list was refused, and one `access.denied` row
  named their Slack member ID.
- A plain bot's run wrote `access.allowed` with no scopes required. On its
  paused run, a click by someone who may not decide wrote `access.denied` on
  `/continue`, and the owner's click `access.allowed`, also with none.
- Super Agent without a default role answered and wrote `access.allowed` on
  `SLACK /teams/superagent/runs` with no scopes required.
- A Stop by someone other than the owner wrote `access.denied` on
  `.../runs/{run_id}/cancel` with them as actor; the owner's Stop wrote
  `access.allowed`.
- An approver's click, when the owner's permission check raised, got
  "Permissions for this run could not be checked" and wrote `access.denied`.
- Each allowed message wrote one row.
- Unit tests only: the Task result row, allowed once posted, denied when held
  back, retried after a check that raised
  (`test_a_result_posted_or_held_back_is_recorded_as_a_read_of_its_task`,
  `test_a_result_retried_after_a_failure_is_recorded_once_posted`).

---

## Validation

- `Slack(...)` raises `ValueError` when the token, the signing secret, or the
  entity is missing.
- With `OS_SECURITY_KEY` set, Slack still answered. AgentOS routes answered 401
  without the key and 200 with it; unsigned `/slack/events` and
  `/slack/interactions` requests answered 403, also with the key as bearer.
- A message sent while the server was down was redelivered by Slack and
  answered once.
- `slack_bolt` 1.29.0, the floor of the `slack` extra, answered real messages.
- The shipped `manifest.json` passed Slack's `apps.manifest.validate` with no
  warnings.
- `chat.stopStream` with `session_status="processing"` and `"suspended"`
  returned ok in both views; an invalid value returned `invalid_arguments`.

---

## Offline verification, 2026-12-24

Used the development interpreter. The demo environment lacked Slack Bolt.

### peer_agents.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/17_slack/peer_agents.py`

**Description:** Loaded two Slack apps with synthetic credentials. Sent unsigned requests to both event and interaction routes. Replaced the Slack API call with a test double.

**Result:** Unsigned calls received 403. Only the researcher accepted peer apps. The coordinator supplied the fixture channel and thread and mentioned the researcher. It skipped the tool call without a thread. No Slack messages or searches were sent.

---

### streaming_ux.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/17_slack/streaming_ux.py`

**Description:** Checked the mounted Slack event and interaction routes with synthetic credentials and inspected streaming settings.

**Result:** Unsigned requests received 403. Streaming, plan mode and both suggested prompts were configured. Slack rendering, search and Stop delivery remain untested.

---

## 2026-12-24 offline startup checks

Both environments imported the module without creating files. The development environment used the real interface SDK with dummy credentials and in-process HTTP requests. The demo environment reported the missing optional Slack extra on startup. No live bot or model calls.

### authorize_senders.py

**Status:** PASS (offline)

**Result:** Started the ASGI app with local Slack credentials and verified 401 for missing or invalid tokens, 403 for a role change by an ordinary user and 200 for the admin grant. The platform role survived a restart. Missing and short secrets failed before database setup.

### super_agent.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/05_agent_os/17_slack/super_agent.py` in development and demo with simulated server startup and temporary SQLite in place of PostgreSQL. Demo used the local development Slack dependency.

**Result:** Import and server setup created no sample task. Two explicit preparations created distinct ready Tasks held for a manual start. Checked blank operator rejection, the configured mapping and the local workflow step. Two framework tests covered mapped and unmapped senders. No Slack traffic, live database, model or queue worker.

---

## 2026-12-25 · Offline verification

Both Python environments used this branch, synthetic credentials and temporary SQLite storage. For each file below, imported the app, intercepted its standalone launch at `127.0.0.1:7777` and exercised the webhook in process. No network traffic or real messages. The dispatch fixtures replaced the entity run and outgoing SDK calls. The demo interpreter used a cached slack-bolt 1.31.2. Invalid event and interaction signatures returned 403. Duplicate events did not start new runs. Separate tool tests used the real agent and database with simulated OpenAI Responses. No live UI, provider, file transfers or searches.

### basic.py

**Status:** PASS (offline)

**Description:** Direct message reached the assistant with the sender and thread IDs. An ordinary channel message was ignored.

### thread_followups.py

**Status:** PASS (offline)

**Description:** A signed mention and its untagged reply used the same session. A direct message was separate.

### access_control.py

**Status:** PASS (offline)

**Description:** The operator ran as billing-operator-1. An unmapped sender was refused. Denying a saved cancellation kept C-42 active.

**Factory follow-up:** Both interpreters imported the file without credentials, Slack SDKs, file creation or output. Each of five missing settings prevented database creation. The standalone launcher passed the callable to Uvicorn with `factory=True` on `127.0.0.1:7777`. Two app constructions kept one billing role with only agent read and run permissions, verified by reopening the temporary SQLite database. Signed fixture messages dispatched the mapped operator and returned a private refusal for the unmapped sender. The approval check accepted the owner and named approver and rejected an unrelated user. No live clicks or network access.

### hitl_confirmation.py

**Status:** PASS (offline)

**Description:** C-42 stayed active while paused. Reloading the run and confirming the tool changed only the in-memory sample to cancelled.

### hitl_external_execution.py

**Status:** PASS (offline)

**Description:** The tool exposed the demo diagnostic. Resuming with synthetic pod status completed without a subprocess.

### hitl_incident_commander.py

**Status:** PASS (offline)

**Description:** Reloaded the diagnostic pause and submitted sample output. Two more drills reloaded all four pauses from SQLite. Approving a restart produced the simulated result. Denying it skipped that tool. Each path recorded one retrospective with the chosen owner and reached the terminal tool.

### hitl_user_input.py

**Status:** PASS (offline)

**Description:** The model schema omitted priority and component. Providing both on the saved requirement created one in-memory ticket.

### multiple_bots.py

**Status:** PASS (offline)

**Description:** Replayed the same event and thread at both prefixes. Each routed to its own bot with distinct credentials and session IDs. Crossed signatures returned 403.

### slack_tools.py

**Status:** PASS (offline)

**Description:** An upload paused before the SDK ran. Reloading and declining the requirement completed the run without any transfer.

### team.py

**Status:** PASS (offline)

**Description:** A signed message reached the team with its team-specific session. Specialist responses and workspace searches were not exercised.

### user_memory.py

**Status:** PASS (offline)

**Description:** Two threads shared a confirmed email identity but used different sessions. An unconfirmed address fell back to the member ID. Memory capture was not exercised.

### workflow.py

**Status:** PASS (offline)

**Description:** A signed message reached the workflow with the expected sender and thread session. No research or writing steps ran.
