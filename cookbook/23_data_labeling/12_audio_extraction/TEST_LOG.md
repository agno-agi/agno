# Test Log - 12_audio_extraction

## 2026-12-28 · Offline verification

All three scripts used audio/wav for the conversation. Missing audio, failed runs and malformed results were rejected.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/12_audio_extraction/call_summary.py` | PASS | 1 |
| `python cookbook/23_data_labeling/12_audio_extraction/meeting_notes.py` | PASS | 1 |
| `python cookbook/23_data_labeling/12_audio_extraction/summarize_call.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `summarize_call.py` | PASS | 1 | Extracted structured fields from placeholder audio bytes. A simulated HTTP 404 stopped the run before inference. |
| `call_summary.py` | PASS | 1 | Extracted structured fields from placeholder audio bytes. A simulated HTTP 404 stopped the run before inference. |
| `meeting_notes.py` | PASS | 1 | Extracted structured fields from placeholder audio bytes. A simulated HTTP 404 stopped the run before inference. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### summarize_call.py

**Status:** PASS

**Description:** Downloads `sample_conversation.wav` and extracts a generic `CallSummary` (caller_intent, key_topics, next_action) via `output_schema` on a Gemini agent.

**Result:** Returned `CallSummary(caller_intent='Discuss taking on a new project lead role', key_topics=['project lead role', 'career transition'], next_action='The caller will update Liam on their decision or progress with the role')`. 1092 input / 43 output tokens, 4.8s.

---

### call_summary.py

**Status:** PASS

**Description:** Extracts a support-desk-shaped `SupportCall` (issue, resolution_status, customer_sentiment, follow_up_required, notes) with Literal-constrained fields from the same conversation clip.

**Result:** Returned `issue='Discussing the possibility of applying for a new project lead role'`, `resolution_status='unclear'`, `customer_sentiment='neutral'`, `follow_up_required=False`. The model's notes field correctly observed the clip is a conversation between colleagues, not a customer support interaction. 1107 input / 74 output tokens, 4.4s.

---

### meeting_notes.py

**Status:** PASS

**Description:** Extracts `MeetingNotes` (attendees, topics, nested `ActionItem` list) from the conversation clip; instructions require attendees identifiable from the audio and explicitly assigned action items only.

**Result:** Returned `attendees=['Liam']`, `topics=['New project lead role opportunity']`, `action_items=[]` (none explicitly assigned in the clip, consistent with the instructions). 1101 input / 24 output tokens, 3.5s.

---
