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
