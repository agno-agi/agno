# Run Codex through AgentOS

[Draft a support reply](codex_support.py) from a sample ticket, then ask about the same order using the saved session. See [Run Codex](https://docs.agno.com/agent-os/multi-framework/codex) for the walkthrough.

From the Agno repository root, activate a Python 3.12 environment. Use an existing Codex login or set `OPENAI_API_KEY` in your shell. Model requests can incur charges.

```bash
uv pip install -e 'libs/agno[os,sqlite]' 'openai-codex==0.162.1'
python cookbook/99_docs/agent_os/multi_framework/codex_support.py
```

Keep this unauthenticated service on loopback. The native Codex runtime uses read-only permissions and denies requests for additional permissions. This local process runs on your machine. Use sample tickets only.

In a second terminal, send a ticket. Look for an answer about delivery tomorrow, then copy the run ID from the event stream.

```bash
curl -fsSN http://127.0.0.1:7777/agents/support-agent/runs \
  -F 'message=Ticket T-100: the customer asks why order O-100 has not arrived. It shipped yesterday and is due tomorrow. Draft a short reply. Do not use tools.' \
  -F 'session_id=support-demo' \
  -F 'stream=true'
```

Read the saved result. Check for `COMPLETED` before sending a follow-up.

```bash
RUN_ID="paste-the-run-id"
curl -fsS "http://127.0.0.1:7777/agents/support-agent/runs/$RUN_ID?session_id=support-demo"
```

Reuse the same session ID. Expect the answer to mention O-100.

```bash
curl -fsSN http://127.0.0.1:7777/agents/support-agent/runs \
  -F 'message=Which order were we discussing?' \
  -F 'session_id=support-demo' \
  -F 'stream=true'
```

Press Ctrl+C to stop the service. Sessions persist in `tmp/codex-support/runs.db` under the directory where you started the script. Use a new session ID to try a different order. Codex can retain native thread files and authentication separately.
