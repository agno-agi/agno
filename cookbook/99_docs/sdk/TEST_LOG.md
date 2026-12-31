# SDK guide checks

## 28 December 2026 · Guide replay

**PASS** Twelve SDK scripts passed in development and demo with scripted Responses and embeddings. Checked notes, conversation history, the broadcast review, saved memory, policy retrieval and the served package response. The [two setup examples](setup/TEST_LOG.md) passed separately.

The development and demo environments used isolated data and simulated OpenAI responses. No live model or embedding requests ran.

### extract.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/extract.py`. Extract a typed package name and version.

**Result:** The request included the Package schema and the script printed `agno 3.3.3`.

---

### serve.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/serve.py`. Expose the extractor on port 8001.

**Result:** Checked the loopback startup arguments. The in-process app served `/docs`, listed `package-extractor` in `/config` and returned both fields from a form submission to `/agents/package-extractor/runs`. No port was opened.

---

### meeting_notes.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/meeting_notes.py`. Find action items by meeting ID.

**Result:** The tool supplied the May 12 deadline to the second request and the answer named Sam. An unknown ID returned the missing-notes message.

---

### stream_notes.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/stream_notes.py`. Inspect the lookup before reading the summary.

**Result:** The streamed answer followed a tool call to `get_meeting_notes`.

---

### conversation.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/conversation.py`. Ask two questions in one session.

**Result:** Both runs of the script started fresh and the follow-up used the response ID from that session's answer.

---

### review_team.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/review_team.py`. Broadcast a field rename to two reviewers.

**Result:** Both named reviewers responded. The leader received both answers before producing the guide.

---

### member_responses.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/member_responses.py`. Show the reviews of a required field.

**Result:** The terminal displayed the combined answer and the final request included both reviews.

---

### async_review.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/async_review.py`. Run the broadcast asynchronously.

**Result:** Both responses reached the async leader and the script printed its final guide.

---

### summarize_logs.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/summarize_logs.py`. Group a filtered list by service.

**Result:** Only the two errors reached the model. Both steps printed and the Python step reported no errors for an input containing only INFO.

---

### memory.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/memory.py`. Compare two sessions for one user.

**Result:** The agent's memory tool wrote a Python preference to a temporary SQLite database and the next session received it. A separate run without the save call printed an empty list.

---

### notes.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/notes.py`. Write and search a release note in SQLite.

**Result:** Two runs found the note. A third preserved modified content at the same path. No model required.

---

### trial_policy.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/sdk/trial_policy.py`. Filter two trial documents by category.

**Result:** An in-memory Chroma search returned only the onboarding policy. Switching the filter to billing returned the payment information. Embeddings were simulated.

---
