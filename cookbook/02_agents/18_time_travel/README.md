# Continue from a point in a run

Ask about Paris, then change the question while keeping different amounts of history. Both scripts use sample data and in-memory SQLite. They set `store=False` so the agent builds each request from the selected local messages.

Set `OPENAI_API_KEY` in an activated environment. Each script makes several model requests that can incur charges. Run from the repository root.

```bash
uv pip install -e 'libs/agno[sqlite]' openai
python cookbook/02_agents/18_time_travel/continue_from.py
```

## Choose how much to keep

[Compare three starting points](continue_from.py) in the same completed run. Match the printed message numbers to the count beside each boundary. The original stays intact and each continuation gets a new run ID in the same session.

| `continue_from` | What the model receives from the original run |
| --- | --- |
| `"end"` | All messages, including the answer about Paris. The next question asks about Lagos. |
| `"last_user"` | Everything through the original user question. The Tokyo request leaves out the Paris lookup and answer. |
| A count of messages | The first `count` messages. The script counts through the first tool result, so the model can answer about Paris using that figure. |

Try passing `after_tool - 1`. A cut between a tool call and its result moves back to the start of the exchange. Check the actual number of messages kept.

## Keep both alternatives

```bash
python cookbook/02_agents/18_time_travel/fork_run.py
```

[Compare two forecasts](fork_run.py). The Tokyo and Lagos runs should name the same Paris run as their parent. Look for three runs in the session. Setting `fork=True` explicitly creates a new run even when the original is unfinished.

To replace just the answer, [regenerate a response](../17_regenerate/). For separate conversation histories, [fork a session](../19_fork_session/). To restart a worker after an interruption, [recover from a checkpoint](../16_checkpointing/).
