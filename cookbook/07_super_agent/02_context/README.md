# Share notes and remember a shipment

Follow the [chapter setup](../README.md#start-locally) and set `OPENAI_API_KEY`. Both exercises make paid calls. Use fictional details.

## Share a project note

[notes_and_memory.py](notes_and_memory.py) puts a shared notebook and individual user preferences in the same SQLite database. Every user and agent with access to the notebook can read its files.

```bash
python cookbook/07_super_agent/02_context/notes_and_memory.py
```

In another terminal, write as Sam and read as Jo.

```bash
curl -sS http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=sam' -F 'session_id=planning' -F 'stream=false' \
  -F 'message=Write "Demo on Wednesday" to project.md in the shared notebook.'
curl -sS http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=jo' -F 'session_id=handoff' -F 'stream=false' \
  -F 'message=Read project.md from the shared notebook. When is the demo?'
```

Jo should find Wednesday. As Sam, ask Super Agent to remember a preference for short answers in user memory. Check for that preference in a fresh session with the same user ID. Keep it out of the shared note.

## Recall a shipment after compaction

[Compaction](compaction.py) sends seven messages including five long notes. Summaries and tool calls can incur additional charges. Token counting may download a tokenizer on first use. The script uses a temporary SQLite database.

```bash
python cookbook/07_super_agent/02_context/compaction.py
```

Look for the number of compactions and the change in token count. Compare the final answer with the original details, including account `77-4419-KX` and the Rotterdam depot. If the model searches the stored originals, the script prints the search arguments. Raise the threshold to compare how often the conversation gets summarized.
