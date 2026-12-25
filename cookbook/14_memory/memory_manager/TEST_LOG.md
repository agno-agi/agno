# Memory manager checks

## 2026-12-24

Use `.venvs/demo/bin/python cookbook/14_memory/memory_manager/<file>`. These checks ran with disposable SQLite databases and blocked network connections. Model fixtures supplied local responses and used the manager's real add tool.

| File | Offline status | Observed result |
| --- | --- | --- |
| `01_standalone_memory.py` | PASS twice | Inserted two sample memories. Only Jane Mary Doe remained after the replacement and targeted deletion |
| `02_memory_creation.py` | PASS with fixture | Stored a direct entry and passed the conversation to the manager |
| `03_custom_memory_instructions.py` | PASS with fixture | Two profiles ran with separate managers. Capture quality remains unverified |
| `04_memory_search.py` | PASS twice | The oldest entry was hiking, the newest was reading. The optional model search was skipped |
| `05_db_tools_control.py` | PASS with fixture | Agentic requests exposed only the add and update tools to the memory manager |

No live model output was evaluated.

### Local runner check on 24 December 2026

**Status** PASS

**Description** With the OpenAI key unset, the batch runner ran
`01_standalone_memory.py` and `04_memory_search.py` without arguments.

**Result** Both completed using in-memory SQLite. The runner omitted
agentic search. Token-counting previews remain outside the offline list
because a first run may download tokenizer data.

### 01_standalone_memory.py

**Status:** PASS (local, 2026-12-25)

**Description:** Run the standalone SQLite example twice.

**Result:** In each fresh database the updated name was the only remaining entry. No provider was needed. Verified with the development and demo interpreters with external connections blocked.

---

### 02_memory_creation.py

**Status:** PASS (local, 2026-12-25)

**Description:** Store a direct entry and extract facts for a different user.

**Result:** The extraction request contained the chess conversation and excluded the first user's entry. Simulated the model's memory tool call and checked real SQLite readback. Verified with the development and demo interpreters with external connections blocked.

---

### 03_custom_memory_instructions.py

**Status:** PASS (local, 2026-12-25)

**Description:** Compare custom and default capture on the same sample text.

**Result:** Only the first model request included the academic restriction. Both scripted tool calls wrote to their own SQLite profiles. Live model selection was untested. Verified with the development and demo interpreters with external connections blocked.

---

### 04_memory_search.py

**Status:** PASS (local, 2026-12-25)

**Description:** Compare time-based lookups and optional model selection.

**Result:** Two fresh runs selected hiking first and reading last. With --agentic a simulated valid ID selected hiking and an unknown ID returned an empty list. Verified with the development and demo interpreters with external connections blocked.

---
