# Test Log - 18_quality_review

## 2026-12-28 · Offline verification

Two independent labels agreed for one contact. Only the disputed case reached adjudication. Four additional cases stopped on missing results. SQLite storage was temporary.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/18_quality_review/review_contacts.py` | PASS | 7 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `review_contacts.py` | PASS | 7 | Ran the real parallel workflow with temporary SQLite storage. Agreement skipped adjudication, disagreement invoked it once and malformed results at each of four stages failed the workflow. |

Tested 2026-07-18 against `gemini-3.5-flash` (labeler A) and `claude-opus-4-7` (labeler B, reviewer, adjudicator), agno 2.7.4.

### review_contacts.py

**Status:** PASS

**Description:** Labeler / reviewer / adjudicator pipeline expressed as an agno Workflow (Parallel labelers, reviewer, Condition-gated adjudicator) on a Contact extraction task. The demo runs two inputs - a clean one and one with deliberately conflicting details - and prints the full step trail for both, exercising both the skip path and the adjudication path.

**Result:** Clean input: both labelers returned identical Contact objects (name='Liam Ortega', email='liam@meadow.io', company='Meadow', title='Support Engineer'), the reviewer returned needs_adjudication=False, and the trail shows the Condition skip ('Condition Adjudicate not met - skipped 1 steps'). Conflicting input: the labelers disagreed on name ('Dr. Sarah Chen-Watanabe' vs 'Sarah Chen') and title ('Principal Scientist and acting Head of Platform' vs 'Principal Scientist'); the reviewer flagged both fields with per-field reasons; the adjudicator ran and emitted FinalLabel(contact=Contact(name='Sarah Chen', email='s.chen@nova-labs.io', phone='+1-415-555-0177', company='NovaLabs', title='Principal Scientist and acting Head of Platform')). Which fields disagree can vary run to run; the conflicting input is constructed so that at least one field reliably does.

---
