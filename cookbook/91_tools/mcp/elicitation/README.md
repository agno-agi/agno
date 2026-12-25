# mcp/elicitation

Answer an MCP server's request for user input, mid tool call, with `elicitation_handler`.

## Files

- `server.py` — a local MCP server whose `book_table` tool asks the user for a party size and time.
- `agent.py` — an agent that connects to the server and answers on the console.
- `team_agent.py` — the same tool on a member of a team: the handler answers the member's question, and gets the member's run as `run_context`.
- `pause_server.py` — a local MCP server whose `plan_trip` tool asks two questions in turn, on the 2026-07-28 protocol.
- `pause_run.py` — an agent whose run pauses on each question and continues with the answer.
- `pause_agentos.py` — the same agent served by AgentOS, so each question shows as a form in the AgentOS UI.
- `team_pause_run.py` — the same tool on a member of a team: the member's question pauses the team's run, and the team routes the answer back to it.
- `team_pause_agentos.py` — that team served by AgentOS, so the member's questions show as forms on the team's chat in the AgentOS UI.
- `workflow_agent.py` — the same tool on a workflow step's agent: the handler answers, and the workflow never pauses.
- `workflow_pause_run.py` — the same tool on a workflow step's agent: each question pauses the workflow, and its `acontinue_run` routes the answer back to the step.
- `workflow_pause_agentos.py` — that workflow served by AgentOS.
- `workflow_team_pause_run.py` — the same tool on a member of a workflow step's team: each question pauses the workflow, and the answer is routed through the team to the member.
- `url_mode/`: a tool that asks the user to open a link instead of filling in a form (URL elicitation).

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
- Works for an agent's run and a team's run with `acontinue_run`, whether the tool is the team's own or a member's: a member's question is lifted to the team run, stamped with the member, and the answer is routed back to it (`team_pause_run.py`). It works for a workflow step's agent or team too: the workflow pauses with a step requirement holding the question, and its `acontinue_run` routes the answer back (`workflow_pause_run.py`, `workflow_team_pause_run.py`). Inside a Parallel step, or with a question that is neither a form of strings, numbers and booleans nor a link (see `url_mode/`), the tool call returns an error instead. A team's or a workflow's `continue_run` (sync) refuses a call paused mid-way, as an agent's does.
- Not supported with `elicitation_handler`, `enable_tasks` or `session`.

A tool can also ask the user to open a link instead of a form: see [`url_mode/`](url_mode/README.md).

## Run

```bash
python cookbook/91_tools/mcp/elicitation/agent.py
```

```bash
python cookbook/91_tools/mcp/elicitation/team_agent.py
```

```bash
python cookbook/91_tools/mcp/elicitation/pause_run.py
```

```bash
python cookbook/91_tools/mcp/elicitation/team_pause_run.py
```

```bash
python cookbook/91_tools/mcp/elicitation/workflow_agent.py
```

```bash
python cookbook/91_tools/mcp/elicitation/workflow_pause_run.py
```

```bash
python cookbook/91_tools/mcp/elicitation/workflow_team_pause_run.py
```

### Answer forms in AgentOS

Install the server dependencies and set `OPENAI_API_KEY`. Model calls can incur charges. Use sample data. Each app keeps sessions in a separate SQLite file under `tmp/` in your working directory. A run can include form answers.

```bash
uv pip install "agno[os,mcp]" openai
python cookbook/91_tools/mcp/elicitation/pause_agentos.py
```

Run one app at a time. The app listens on `http://127.0.0.1:7777` and starts [pause_server.py](pause_server.py) over stdio. Keep both scripts together. Connect the local app in [AgentOS](https://os.agno.com) and choose **Trip Agent**. Ask “Plan me a trip to Lisbon.” Enter Madrid in the departure form, then 3 in the nights form. Look for a three-night stay in Lisbon. Try declining the second question on a new run.

| Run from the repository root | Where to answer |
| --- | --- |
| `python cookbook/91_tools/mcp/elicitation/team_pause_agentos.py` | Open **Travel Team** and answer the Trip Planner’s questions in the team chat. |
| `python cookbook/91_tools/mcp/elicitation/workflow_pause_agentos.py` | Run **Trip Workflow** with the same request. Resolve the pending question on the **Plan** step each time. |

For a separate ASGI runner, use the `create_app` factory. For example, run `uvicorn pause_agentos:create_app --factory --app-dir cookbook/91_tools/mcp/elicitation --host 127.0.0.1 --port 7777`.
