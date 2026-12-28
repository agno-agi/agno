# Memory manager checks

## 28 December 2026 · Offline execution

External services and model responses were simulated.

### academic_interests.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/03_memory_manager/academic_interests.py` in isolation.

**Result:** Only the customized manager received the academic capture instruction. The profiles stored distinct records.

---

### extract_facts.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/03_memory_manager/extract_facts.py` in isolation.

**Result:** The extraction request received the second user's conversation and excluded the first user's record.

---

### limit_memory_tools.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/03_memory_manager/limit_memory_tools.py` in isolation.

**Result:** The manager exposed add and update tools without delete or clear. The second tool call replaced the photography hobby.

---

### search_memories.py

**Status:** PASS

**Description:** Ran `cookbook/14_memory/03_memory_manager/search_memories.py` in isolation.

**Result:** The local query found hiking first and reading last. Scripted agentic selection returned the matching record and ignored an unknown ID.

---

## 2026-12-24

Use `.venvs/demo/bin/python cookbook/14_memory/03_memory_manager/<file>`. These checks ran with disposable SQLite databases and blocked network connections. Model fixtures supplied local responses and used the manager's real add tool.

| File | Offline status | Observed result |
| --- | --- | --- |
| [edit_profile.py](../00_quickstart/edit_profile.py) | PASS twice | Inserted two sample memories. Only Jane Mary Doe remained after the replacement and targeted deletion |
| `extract_facts.py` | PASS with fixture | Stored a direct entry and passed the conversation to the manager |
| `academic_interests.py` | PASS with fixture | Two profiles ran with separate managers. Capture quality remains unverified |
| `search_memories.py` | PASS twice | The oldest entry was hiking, the newest was reading. The optional model search was skipped |
| `limit_memory_tools.py` | PASS with fixture | Agentic requests exposed only the add and update tools to the memory manager |

No live model output was evaluated.

### Local runner check on 24 December 2026

**Status** PASS

**Description** With the OpenAI key unset, the batch runner ran
[edit_profile.py](../00_quickstart/edit_profile.py) and `search_memories.py` without arguments.

**Result** Both completed using in-memory SQLite. The runner omitted
agentic search. Token-counting previews remain outside the offline list
because a first run may download tokenizer data.

### [edit_profile.py](../00_quickstart/edit_profile.py)

**Status:** PASS (local, 2026-12-25)

**Description:** Run the standalone SQLite example twice.

**Result:** In each fresh database the updated name was the only remaining entry. No provider was needed. Verified with the development and demo interpreters with external connections blocked.

---

### extract_facts.py

**Status:** PASS (local, 2026-12-25)

**Description:** Store a direct entry and extract facts for a different user.

**Result:** The extraction request contained the chess conversation and excluded the first user's entry. Simulated the model's memory tool call and checked real SQLite readback. Verified with the development and demo interpreters with external connections blocked.

---

### academic_interests.py

**Status:** PASS (local, 2026-12-25)

**Description:** Compare custom and default capture on the same sample text.

**Result:** Only the first model request included the academic restriction. Both scripted tool calls wrote to their own SQLite profiles. Live model selection was untested. Verified with the development and demo interpreters with external connections blocked.

---

### search_memories.py

**Status:** PASS (local, 2026-12-25)

**Description:** Compare time-based lookups and optional model selection.

**Result:** Two fresh runs selected hiking first and reading last. With --agentic a simulated valid ID selected hiking and an unknown ID returned an empty list. Verified with the development and demo interpreters with external connections blocked.

---
