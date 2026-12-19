# Trace coding agents

Install the packages for the examples you want to run and sign in to the corresponding CLI.

```bash
pip install 'agno[os,codex,claude]'
codex login
claude auth login
```

Run these commands from this directory. Each example uses a separate SQLite database under `tmp/`.

| Command | What to inspect |
| --- | --- |
| `python codex_agent.py` | A Codex run and its shell commands |
| `python claude_agent.py` | A Claude Code run and its file read |
| `python workflow.py` | The parent of each span in a review workflow |
| `uvicorn agent_os:app` | Both agents in one AgentOS instance |

For the server example, connect the control plane to `http://localhost:8000`. Ask either agent to read
`agent_os.py` and explain where traces are stored. Open **Traces** and select the run to inspect its tools.
You can also query `GET /traces` and `GET /traces/{trace_id}`.

The agent span carries usage reported for the turn. Tool spans summarize arguments and results to avoid
copying file contents, patches and shell output into traces. Prompts and final answers can still include
sensitive text. Set `OPENINFERENCE_HIDE_INPUTS=true` and `OPENINFERENCE_HIDE_OUTPUTS=true` before starting
the process to hide them.
