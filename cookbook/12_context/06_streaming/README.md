# Follow calls between agents

Run from the repository root with `openai` and `OPENAI_API_KEY` in the
[demo environment](../README.md). Model calls can incur charges.

```bash
.venvs/demo/bin/python cookbook/12_context/06_streaming/wiki_events.py
```

[Wiki events](wiki_events.py) prints tool calls from the parent and the
reader. Look for `query_wiki`, then `read_file` and a single final answer.
Set `stream_sub_agent_events=False` to hide the reader's tool calls.

## Stream wiki searches through AgentOS

Compare [a single wiki](wiki_agent_os.py) with [two wikis](multiple_wikis.py).

Install `agno[os]` if needed and set `OPENAI_API_KEY`. Start one server at a time. Each server has a private, temporary wiki and read-only query tools. Open [the configuration endpoint](http://127.0.0.1:7777/config) to confirm the agent ID. Requests to the run endpoint make paid OpenAI calls.

```bash
.venvs/demo/bin/python cookbook/12_context/06_streaming/wiki_agent_os.py
```

From a second terminal, watch for `query_wiki` and the reader's `read_file` events.

```bash
curl -N http://127.0.0.1:7777/agents/wiki-assistant/runs \
  -F 'message=How do we deploy our service? Cite the wiki page.' \
  -F stream=true -F stream_events=true
```

Stop the server with Ctrl+C, then try two wikis.

```bash
.venvs/demo/bin/python cookbook/12_context/06_streaming/multiple_wikis.py
```

In the second terminal, ask a question that needs both `query_arch` and `query_ops`.

```bash
curl -N http://127.0.0.1:7777/agents/platform-assistant/runs \
  -F 'message=Which database backs the user service and what should I check if it slows down?' \
  -F stream=true -F stream_events=true
```

Stop the server with Ctrl+C to release its temporary directory.
