# Team compaction checks

## 28 December 2026 · Replay four ways to compact history

**PASS** Checked manual compaction, events, member history, archive search and failure paths with temporary databases and scripted responses in both environments. Live generation and tokenizer downloads were excluded.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### team_compaction.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/08_context_management/compaction/team_compaction.py` from the repository root.

**Result:** The saved summary retained the budget. Also checked summary failure.

---

### team_compaction_events.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/08_context_management/compaction/team_compaction_events.py` from the repository root.

**Result:** Verified event order with compaction and a control with no compaction.

---

### team_compaction_members.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/08_context_management/compaction/team_compaction_members.py` from the repository root.

**Result:** The researcher compacted independently of the leader. Direct answers left no member record.

---

### team_compaction_searchable_archive.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/08_context_management/compaction/team_compaction_searchable_archive.py` from the repository root.

**Result:** The archive search returned the original bin and quantity. Checked the skipped-search case too.

---
