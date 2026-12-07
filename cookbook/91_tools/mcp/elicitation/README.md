# mcp/elicitation

Answer an MCP server's request for user input, mid tool call, with `elicitation_handler`.

## Files

- `server.py` — a local MCP server whose `book_table` tool asks the user for a party size and time.
- `agent.py` — an agent that connects to the server and answers on the console.

## How it works

Pass `elicitation_handler` to `MCPTools`. It is called as `handler(message, response_type, params, context)`:

- Return the data (a dict or an instance of `response_type`) to accept.
- Return `ElicitResult(action="decline")` or `ElicitResult(action="cancel")` to refuse.

The handler can be sync or async. Without a handler, a tool that elicits fails with `Elicitation not supported`.

The same handler works with both protocol modes:

- `protocol_mode="legacy"` (default): the server pushes the question while the call is open (`ctx.elicit()`). The handler runs inside the tool call, so it must answer within `timeout_seconds` (default 10). Raise it when a person answers, as `agent.py` does.
- `protocol_mode="auto"`: on the 2026-07-28 protocol the server returns an `InputRequiredResult`, and the client answers and retries the call. The server's tool must use that pattern, since `ctx.elicit()` is not available there.

`elicitation_handler` cannot be combined with `session`. Set the callback on your own session instead.

Limits:

- A sync handler runs in a thread, which cannot be cancelled. If the tool call times out first, the handler keeps running (an `input()` prompt keeps waiting), its answer is dropped, and `MCPTools` logs a warning. Give a person enough `timeout_seconds`, or use an async handler, which is cancelled with the call.
- One handler serves every run of the toolkit and receives no Agno run context, so it cannot tell which user or session is asking. It suits a single user, as in a console app; it cannot route questions to different users in AgentOS.
- A URL elicitation (`ElicitRequestURLParams`) has no `requested_schema`. Check the params type before reading it, as `agent.py` does.

## Run

```bash
.venvs/demo/bin/python cookbook/91_tools/mcp/elicitation/agent.py
```

Requires `OPENAI_API_KEY`.
