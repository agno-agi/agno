# mcp/elicitation

Answer an MCP server's request for user input, mid tool call, with `elicitation_handler`.

## Files

- `server.py` — a local MCP server whose `book_table` tool asks the user for a party size and time.
- `agent.py` — an agent that connects to the server and answers on the console.
- `pause_server.py` — a local MCP server whose `plan_trip` tool asks two questions in turn, on the 2026-07-28 protocol.
- `pause_run.py` — an agent whose run pauses on each question and continues with the answer.
- `pause_agentos.py` — the same agent served by AgentOS, so each question shows as a form in the AgentOS UI.
- `link_server.py` — a local MCP server whose `connect_calendar` tool asks the user to sign in on a web page (URL elicitation). It serves that page itself on `http://127.0.0.1:8765` and reports the calendar connected only once the page was submitted.
- `link_run.py` — an agent whose run pauses on the link and continues once the user chooses Continue or Decline.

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
- One handler serves every run of the toolkit. To tell runs apart, add a `run_context` parameter after the four arguments, one that accepts a keyword argument (a fourth parameter named `run_context` still receives fastmcp's context). It receives the `RunContext` of the run whose tool asked, with its `run_id`, `session_id` and `user_id`, or `None` when no run can be named, so always handle `None`:

  ```python
  async def ask_user(message, response_type, params, context, run_context=None):
      if run_context is None:
          return ElicitResult(action="decline")  # no run to route the question to
      user_id = run_context.user_id
      ...
  ```

  Whether a run can be named depends on the protocol the connection negotiated, not on `protocol_mode` alone (`"auto"` falls back to the older protocol with a server that does not speak 2026-07-28):

  - 2026-07-28 (the server asks through `InputRequiredResult`), and tasks: set for a tool call made by an Agno run.
  - Older protocol (the server pushes `elicitation/create`): `None` on the toolkit's shared connection, where the question cannot be tied to a tool call. Set for a run with its own connection (`header_provider` over HTTP).
  - A tool call made outside an Agno run, such as calling the toolkit directly: `None`.

  To have a person answer later instead, use `pause_on_elicitation` (below).
- A URL elicitation (`ElicitRequestURLParams`) has no `requested_schema`. Check the params type before reading it, as `agent.py` does.

## Pause the run instead

Set `pause_on_elicitation=True` and no handler is needed (it uses `protocol_mode="auto"`, set for you unless you pass `"legacy"`). When a tool asks, the run pauses with a user input requirement, like any human-in-the-loop tool:

```python
response = await agent.arun("Plan me a trip to Lisbon.")
while response.is_paused:
    for requirement in response.active_requirements:
        # Each round asks its own fields: "city" first, then "nights"
        answers = {field.name: input(f"{field.description} ") for field in requirement.user_input_schema}
        requirement.provide_user_input(answers)
    response = await agent.acontinue_run(
        run_id=response.run_id, session_id=response.session_id, requirements=response.requirements
    )
```

- Each form field becomes a `UserInputField`. A field name asked in two questions at once gets a unique id prefixed with the question's id, as in `origin.city`, and keeps its original name as a label in `description`.
- A field the form does not require has `required=False`: leave it empty (`None` or `""`) and it is left out of the answer.
- An answer is converted to the form's type only when nothing is lost: `"4"` becomes `4`, but `"2.9"` for an integer or `"treu"` for a boolean is rejected.
- The form's limits are checked too: choices (`enum`, or `oneOf` with `const`), `minLength`/`maxLength`, `minimum`/`maximum`, and the `email`, `uri`, `date` and `date-time` formats. A field's choices are listed in its `description`, a titled choice as `First (q1)`; either the title or the value is accepted, unless the title is ambiguous.
- A rejected answer is never sent to the server: the run pauses again on the same question, with the reason added to the field's `description`.
- To decline instead of answering, call `requirement.reject()` (a REST client sends the requirement back with `"confirmation": false`). Every question of that round goes to the server as `decline`, and the server decides what follows: `pause_server.py` stops planning, and `pause_run.py` declines when you type `decline`.
- The answers go back to the server, which may ask again: the run then pauses once more.
- The call's arguments and the server's request state are stored with the run. A continue request cannot change them, and any process with the same database can continue the run.
- The server's request state expires (10 minutes by default in FastMCP). A late answer fails the tool call, and the model sees the error.
- The server must ask through `InputRequiredResult`; `ctx.elicit()` needs the open call of `protocol_mode="legacy"`, which cannot pause.
- The client tells servers it can answer forms and links (the `elicitation` capability), so a server that checks before asking, as AgentOS's MCP server does, still asks. If `"auto"` falls back to the older protocol and the server pushes a question over the open call, it is cancelled with a warning.
- Works for an agent's own run with `acontinue_run`. In a team, a workflow, or with a question that is neither a form of strings, numbers and booleans nor a link (see below), the tool call returns an error instead.
- Not supported with `elicitation_handler`, `enable_tasks` or `session`.

### A link instead of a form

A tool can ask the user to open a link instead, to finish a step on the server's own page such as a sign-in or a payment (URL elicitation). The run pauses with a `url_action` requirement:

```python
for requirement in response.active_requirements:
    if requirement.needs_url_action:
        for link in requirement.tool_execution.url_requests:
            print(link["message"], link["url"])
        requirement.continue_url_action()  # or requirement.reject()
```

- `continue_url_action()` asks the tool to retry. The server, not Agno, decides whether the step is complete, and may ask again: in `link_run.py`, continuing before pressing Connect on the page asks for the same link again.
- `reject()` declines the links, as it declines a form (a REST client sends `"confirmation": false`); the server is told. Leaving the requirement unanswered (closing the prompt) keeps the run paused.
- All the links of one round come in one requirement. A round that asks for a link and a form together, or for a link that is not `http(s)`, returns an error to the model instead. A link, then a form in the next round, works.
- Agno shows the link and never opens it: the user opens it.
- The AgentOS UI and Slack do not show links yet. In the UI the run shows as paused with nothing to answer; in Slack the pause gets a label and no card. Answer it through the API instead: send the requirement back with `"url_action": "continue"` in its `tool_execution`, or with `"confirmation": false` to decline.
- Only on the 2026-07-28 protocol. A server on the older protocol that answers with the `-32042` URL-elicitation-required error is not handled yet.

## Run

```bash
.venvs/demo/bin/python cookbook/91_tools/mcp/elicitation/agent.py
```

```bash
.venvs/demo/bin/python cookbook/91_tools/mcp/elicitation/pause_run.py
```

```bash
.venvs/demo/bin/python cookbook/91_tools/mcp/elicitation/link_run.py
```

```bash
.venvs/demo/bin/python cookbook/91_tools/mcp/elicitation/pause_agentos.py
```

Then connect `http://localhost:7777` at https://os.agno.com, open Trip Agent, and ask "Plan me a trip to Lisbon."

Requires `OPENAI_API_KEY`.
