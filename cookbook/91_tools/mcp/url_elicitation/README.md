# Answer a calendar link from an MCP tool

The [local server](link_server.py) asks you to finish one step on a web page. Pressing **Connect** marks a demo token as complete in memory. There is no calendar account, password or external sign-in.

Run one client at a time from the repository root in a virtual environment with `OPENAI_API_KEY` set. The Python client starts the server over stdio. Model calls can incur charges.

```bash
uv pip install "agno[mcp,sqlite]" openai
python cookbook/91_tools/mcp/url_elicitation/link_run.py
```

1. At the first prompt, type `continue` before opening the page. The server sees that the sign-in is incomplete and asks again.
2. Open the printed link yourself. It uses `http://127.0.0.1:8765/connect` and a temporary token. Press **Connect**, return to the terminal and type `continue`. Look for the calendar connection confirmation.
3. On another run, type `decline` to skip the sign-in. The server should report that the user declined.

Keep the client running while using the page. Set `LINK_SERVER_PORT` to an unused local port such as `9876` before running if port 8765 is busy. The client passes the port to its child server. The [shared link handler](_calendar_link.py) displays only this demo’s loopback link format and never launches a browser. Keep the token private. Paused runs store link details in separate SQLite files under `tmp/` in your working directory. The server forgets its tokens when it stops.

## Try the same pause in AgentOS

Stop the terminal example to free the calendar port. From the repository root,
start [Calendar Agent](link_agentos.py) with `OPENAI_API_KEY` set.

```bash
uv pip install -e "libs/agno[mcp,os,sqlite]" openai
python cookbook/91_tools/mcp/url_elicitation/link_agentos.py
```

Connect `http://127.0.0.1:7777` in [Agno OS](https://os.agno.com), open
**Calendar Agent** and ask “Connect my calendar.” The run pauses with a
`url_action` requirement. The tool call sets `requires_url_action` to true
and provides the prompt and link in `url_requests`. Open the local link, press
**Connect** and continue the run. Try continuing before pressing **Connect**
to see the same link again, or decline to leave the calendar disconnected.

Keep AgentOS running until you finish. It saves runs in
`tmp/mcp_link_agentos.db`, but restarting the server clears the pending
calendar tokens. Stop it with Ctrl+C.

For the agent REST endpoint, send the current paused tool call in the
`tools` form field as a JSON array. Set its `confirmed` field to `true` to
continue or `false` to decline. If the server asks again, use the latest
unanswered call from the new response. The URL can stay the same while the
`pause_id` changes.

## Choose how to reply

Substitute a filename in the command above. The team delegates to the Calendar Agent. The workflow routes the decision through its Connect step.

| Who runs the tool | Answer in a handler | Pause and continue |
| --- | --- | --- |
| Agent | — | [link_run.py](link_run.py) |
| Team member | [team_link_handler.py](team_link_handler.py) | [team_link_run.py](team_link_run.py) |
| Workflow step’s agent | [workflow_link_handler.py](workflow_link_handler.py) | [workflow_link_run.py](workflow_link_run.py) |

- With `elicitation_handler`, the run stays active. The handler checks for `ElicitRequestURLParams` and returns `ElicitResult` with `accept` or `decline`. These examples configure a 300-second timeout for the MCP client.
- With `pause_on_elicitation=True`, the run pauses on a `url_action` requirement. Read `tool_execution.url_requests` and wait for a decision. Call `confirm()` to ask the server to check again, or `reject()` to decline. Pass the updated requirements to `acontinue_run()`. Only the server can confirm completion.
- When sending a serialized run requirement, set `confirmation` to `true` or `false`. Leaving the requirement unanswered keeps the run paused.

Both versions use `protocol_mode="auto"` and a server that supports the 2026-07-28 protocol. A legacy server’s `-32042` URL error cannot trigger this flow. A round can contain several links in one requirement. A mixed form and link in the same round or a non-HTTP(S) link causes an error. A link followed by a separate form works.

For forms, validation and request-state expiry, see the [elicitation guide](../elicitation/README.md).
