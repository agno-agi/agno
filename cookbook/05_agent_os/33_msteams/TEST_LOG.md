# Test Log: 33_msteams

### basic.py

**Status:** PENDING - current live round not yet run

**Description:** One persistent Agent behind `MSTeams`. Run with
`.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/basic.py`. Paste an image or upload a PDF
in a personal chat with `supportsFiles: true` to verify inbound media.

**Result:** In the previous Teams client round (2026-09-02), the bot replied in
personal chat and channel threads, described images, summarised PDFs, and
reported skipped ZIPs without dropping the accompanying text. An addressed
`/new` selected a new session for subsequent messages. These outcomes have not
been rechecked on the current revision.

---

### proactive_alert.py

**Status:** PENDING - current live round not yet run

**Description:** Deliver a proactive alert after a personal Teams message. Run
with `.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/proactive_alert.py`.

**Result:** Delivery against the current personal-chat and tenant rules is not yet verified live.

---

### multiple_bots.py

**Status:** PENDING - live round not yet run

**Description:** Serve two Teams bots with separate app credentials and session histories.

**Result:** No live result recorded.

---

### reasoning_agent.py

**Status:** PENDING - live round not yet run

**Description:** Send the agent's reasoning steps (ReasoningTools) before its final reply.

**Result:** Offline coverage verifies the reasoning steps and answer arrive in order.
The live provider has not been checked.

---

### team.py

**Status:** PENDING - live round not yet run

**Description:** Route a Teams message to a specialist Team.

**Result:** No live result recorded.

---

### workflow.py

**Status:** PENDING - live round not yet run

**Description:** Run a research-then-writing Workflow from a Teams message.

**Result:** No live result recorded.

---
