# FileSystem tests · 02_durable_records

## 28 December 2026 · Offline execution

Both development and demo interpreters used isolated stores. Scripted model responses exercised the real file tools.

### radar_news_delta.py

**Status:** PASS

**Description:** Ran `python cookbook/13_filesystem/02_durable_records/radar_news_delta.py` offline.

**Result:** The second day added two new stories. All five IDs were present across the two partitions.

---

### triage_tickets.py

**Status:** PASS

**Description:** Ran `python cookbook/13_filesystem/02_durable_records/triage_tickets.py` offline.

**Result:** The second check found the previous tickets and flagged TICKET-103. The log held three distinct IDs.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### triage_tickets.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/13_filesystem/02_durable_records/triage_tickets.py` from the repository root.

**Result:** Two overlapping batches left all three IDs in the log once. The second check reported TICKET-103 as missing.

---

### radar_news_delta.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/13_filesystem/02_durable_records/radar_news_delta.py` from the repository root.

**Result:** The second session saw the three prior IDs before saving two new IDs. The five records spanned two daily files.

---

Tested 2026-07-24 against `gpt-5.5` (OpenAIResponses), agno 2.8.1 (source tree, branch feat/agent-fs at 7df2fad3a).
Re-run fresh at the final sweep (same date): every file in this folder PASS.
Entries quote tool calls and printed state. Model prose varies run to run and is paraphrased rather than quoted.

### Re-run 2026-07-25 - instructions composed explicitly

`fs.tools()` no longer adds its instructions to the system prompt; both agents in this
folder now pass `fs.instructions()` in their own instructions list. Re-tested against
`gpt-5.5` (OpenAIResponses), agno 2.8.2 source tree, branch fix/filesystem-explicit-instructions.

**triage_tickets.py - PASS.** Pass 1 called `check_lines(lines=['TICKET-101', 'TICKET-102'], directory=seen)` on the empty store and appended both to `seen/2026-07-24.md`. Pass 2 called `check_lines` on all three ids and appended only `TICKET-103` with `unique=True`. Final log printed exactly `TICKET-101 / TICKET-102 / TICKET-103`, so the check-before-act protocol still lands from the composed block.

---

### triage_tickets.py

**Status:** PASS

**Description:** The dedupe loop over two overlapping ticket batches: check_lines with directory='seen' before acting, append_file after, second pass acts only on the new ticket.

**Result:** Pass 1 called `check_lines(lines=['TICKET-101', 'TICKET-102'], directory=seen)` then `append_file(path=seen/2026-07-24.md, content=TICKET-101\nTICKET-102)`. Pass 2 called `check_lines(lines=['TICKET-101', 'TICKET-102', 'TICKET-103'], directory=seen)` then `append_file(path=seen/2026-07-24.md, content=TICKET-103)`, appending only the new id, and reported 101 and 102 as already done. The printed record log contained exactly three lines: TICKET-101, TICKET-102, TICKET-103, with no duplicates.

---

### radar_news_delta.py

**Status:** PASS

**Description:** A scheduled news-brief agent run twice over an expanding feed (3 stories, then the same 3 plus 2 new); date-partitioned seen/ files; run 2 must brief only the delta.

**Result:** Run 1 (session `radar-monday`) called `check_lines` on the three Monday ids and appended all three, then briefed three bullets. Run 2 (session `radar-tuesday`, a distinct session, so nothing carried in session state) called `check_lines(lines=['acme-ships-vector-db', 'meridian-raises-b', 'kite-os-release', 'acme-adds-hybrid-search', 'nimbus-gpu-cloud'], directory=seen)` and appended only `acme-adds-hybrid-search` and `nimbus-gpu-cloud`, briefing exactly those two and re-reporting none of the first three. The printed log listed `seen/2026-07-24.md` holding all five ids, one per line, in feed order.

---
