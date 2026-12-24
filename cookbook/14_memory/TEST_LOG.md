# Agent memory checks

## 2026-12-24

Run from the repository root with `.venvs/demo/bin/python cookbook/14_memory/<file>`. The offline checks used the demo interpreter, temporary state, blocked network connections and local response fixtures. The fixture supplied synthetic facts to the manager's add tool. The database, context assembly, agent runs and session handling used the real framework. A fixture pass does not verify model judgment, corrections or search results.

| File | Offline status | Observed result |
| --- | --- | --- |
| `01_agent_with_memory.py` | PASS with fixture | Three turns completed across two sessions with one profile |
| `02_agentic_memory.py` | PASS with fixture | The agent's update tool reached the manager, which exposed add, update and individual delete |
| `03_agents_share_memory.py` | PASS with fixture | The researcher's model input included the interviewer's saved preference |
| `04_custom_memory_manager.py` | PASS with fixture | Both turns wrote sample records through the configured manager. Name omission needs a live check |
| `05_multi_user_multi_session_chat.py` | PASS with fixture | Three user profiles had two records each. Each follow-up contained only that profile's interests |
| `06_multi_user_multi_session_chat_concurrent.py` | PASS with fixture | Concurrent runs retained three distinct profiles and separate follow-up contexts |
| `07_share_memory_and_history_between_agents.py` | PASS with fixture | Both later turns included the prior answer and stored fact |
| `08_memory_tools.py` | PASS with fixture | Both turns completed. The model received memory and web search tools with deletion disabled |

All 21 active examples imported without creating a database file or opening a network connection. The recursive pattern check, Ruff, import sort and format checks passed. No live providers or search services were used.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/14_memory --recursive
ruff check cookbook/14_memory
ruff check --select I cookbook/14_memory
ruff format --check cookbook/14_memory
```

See [manager](memory_manager/TEST_LOG.md), [optimization](optimize_memories/TEST_LOG.md) and [provider](integrations/TEST_LOG.md) results.
