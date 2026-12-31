# Test Log: 33_msteams

## 28 December 2026 · authorize_senders.py

**PASS** In the development environment a locally signed RS256 admin token opened the configuration endpoint and an invalid token was refused. The demo interpreter reported its missing Teams extra. No Teams connection was made.

## 28 December 2026 · Local status and synthetic messages

**PASS** With sample settings and no model key, basic.py mounted the local interface and returned available. Replayed synthetic Bot Framework requests for basic.py, multiple_bots.py, reasoning_agent.py, team.py and workflow.py. Checked invalid tokens, roster lookup, replies and session reset in both interpreters using cached optional packages. No live bot registration, provider calls or delivery.

Tested on 2026-12-11 against Agno source commit `f5174338f5` with this
directory's cookbook changes, live in a Microsoft Teams tenant: an Azure Bot
(single-tenant, client secret) behind a public HTTPS tunnel, messages sent from
a user's personal chat with the bot, and replies read back from the chat through
Microsoft Graph. Model: `gpt-5.5`.

### basic.py

**Status:** PASS

**Description:** In a personal chat, pasted an image and asked "Summarize
this.", uploaded a PDF with the same prompt, uploaded a ZIP, then sent `/new`.

**Result:** The replies described the image and summarized the PDF. The ZIP got
"I couldn't read that file...", and the reply to the accompanying text said the
file was skipped. `/new` answered "New conversation started!" and the next
message ran in a fresh session.

---

### team.py

**Status:** PASS

**Description:** Asked the Team for a troubleshooting checklist for error E-7719
and a short customer update.

**Result:** The leader delegated to both specialists and streamed one reply with
the checklist and the customer update. The reply included the sender's Teams
user ID and conversation ID, which the interface supplies to the model as
context.

---

### workflow.py

**Status:** PASS

**Description:** Asked the Workflow to research passkeys for SaaS apps and write
a short adoption brief.

**Result:** The brief with source links arrived once at the end. Some web
searches returned no results; the Workflow still completed.

---

### reasoning_agent.py

**Status:** PASS

**Description:** Asked for a comparison of response caching and request batching
with `show_reasoning=True`.

**Result:** A `##` step heading and the italic reasoning steps arrived first,
followed by the answer with a table and code blocks.

---

### multiple_bots.py

**Status:** PASS

**Description:** Ran both bots with separate app registrations on `/basic` and
`/research`. Told the basic bot a project name, then asked the research bot for
it.

**Result:** The basic bot confirmed the project name and the research bot did
not know it, so their histories stayed separate.

---

## 2026-12-24 offline startup checks

Both environments imported the module without creating files. The development environment used the real interface SDK with dummy credentials and in-process HTTP requests. The demo environment reported the missing optional Teams extra on startup. No live bot or model calls.

### authorize_senders.py

**Status:** PASS (offline)

**Result:** Started the app with local Teams credentials. Checked HS256 and RS256 with disposable keys, rejected missing or invalid credentials, an ordinary role change and the JWT bypass. The admin grant survived a restart.

## 2026-12-25 · Offline webhook checks

Dev and demo Python 3.12 with locally cached optional packages. Imported
without provider SDKs or credentials and checked for no writes or output.
Checked loopback startup arguments and rejected incomplete or conflicting
settings. Exercised the actual app factories and routers in process with
synthetic credentials, intercepted runs and replies, and networking blocked.
Each prefix used temporary SQLite storage and resumed after a persisted
`/new` session change. No public webhook or provider delivery tested.

Both updated cookbook router tests passed. A separate existing typing
cancellation test passed in dev but failed in demo where the cancelled
task was still pending at the assertion. No framework changes.

### basic.py

**Status:** PASS (offline)

**Result:** Verified a personal message and rejection of invalid tokens and roster mismatch.

### multiple_bots.py

**Status:** PASS (offline)

**Result:** Checked both endpoint and audience pairs and rejected duplicate application IDs.

### reasoning_agent.py

**Status:** PASS (offline)

**Result:** Checked separate reasoning and answer output.

### team.py

**Status:** PASS (offline)

**Result:** Verified streamed team dispatch with a synthetic member identity.

### workflow.py

**Status:** PASS (offline)

**Result:** Verified streamed workflow dispatch with a synthetic member identity.

---
