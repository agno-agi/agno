# Test Log: 33_msteams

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
