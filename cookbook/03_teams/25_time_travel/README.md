# Continue a team run from an earlier message

Run either example from the repository root with an activated environment and `OPENAI_API_KEY` set privately. Model calls by the leader and members may incur charges. Sample lookups use local tables. Each script stores its session in memory with SQLite. The leader uses `store=False` to replay the selected messages without relying on an earlier OpenAI response ID.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/25_time_travel/01_continue_from.py
python cookbook/03_teams/25_time_travel/02_fork_run.py
```

## Compare three boundaries

[Continue a run](01_continue_from.py) prints the original population question, the delegation and the final answer. Each continuation starts from that same completed team run and creates a sibling with a new ID.

| Boundary | What reaches the next request |
| --- | --- |
| `"end"` | The complete original exchange and a request to compare Paris with Lagos. |
| `"last_user"` | The original question followed by a request for Tokyo. The Paris lookup and answer are absent. |
| `after_result` | A count of messages through the last tool result. The leader can read the Paris figure without the original summary. |

Agno adjusts a numeric boundary if necessary to keep a tool call with its result. This script derives the count from the actual messages and stops if delegation never produced a result. Look for four team runs. Member rows have separate IDs.

## Fork explicitly

[Fork the weather request](02_fork_run.py) sets `fork=True` and keeps the last user question. The leader can delegate again. Compare each member’s parent ID with the team IDs to see which run performed the work.

To keep the old delegation results, [regenerate the summary](../24_regenerate/). To branch the entire conversation, [fork the session](../26_fork_session/). See also [checkpoint recovery](../23_checkpointing/).
