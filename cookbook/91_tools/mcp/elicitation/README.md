# Answer a tool’s questions in the terminal

A restaurant tool asks for a party size and a time while its call stays open. A trip planner pauses the run after each question. Try both patterns with fictional answers.

Use a virtual environment with `OPENAI_API_KEY` set. Run from the repository root. Each client starts its sibling Python server over stdio and closes the connection when it finishes. No reservation or travel service is involved. Model calls can incur charges, and answers can appear in model input and saved runs.

```bash
uv pip install "agno[mcp,sqlite]" openai
python cookbook/91_tools/mcp/elicitation/agent.py
```

Enter `3` and `19:00`. Look for a table for three at Luigi’s. Try a blank answer to decline or type `cancel` to cancel the booking.

```bash
python cookbook/91_tools/mcp/elicitation/pause_run.py
```

Enter `Madrid` and `3`. Look for three nights in Lisbon with a flight from Madrid. Try an empty city, then enter `Madrid`. Try `0` or `2.5` for nights. Each form repeats until it has a nonempty city or a positive whole number. Type `decline` at either prompt to stop planning.

## Compare the same interaction across runs

Replace the filename in the command above. In the team examples, the member owns the tool. In a workflow, the step carries the question and the workflow routes the answer back.

| Who runs the tool | Answer in a handler | Pause and continue |
| --- | --- | --- |
| Agent | [agent.py](agent.py) | [pause_run.py](pause_run.py) |
| Team member | [team_agent.py](team_agent.py) | [team_pause_run.py](team_pause_run.py) |
| Workflow step’s agent | [workflow_agent.py](workflow_agent.py) | [workflow_pause_run.py](workflow_pause_run.py) |
| Workflow step’s team member | — | [workflow_team_pause_run.py](workflow_team_pause_run.py) |

For a tool that asks the user to visit a local page, try [URL elicitation](../url_elicitation/README.md).

## Answer during the call

[server.py](server.py) calls `ctx.elicit()` on the legacy protocol. The client passes [the booking callback](_booking.py) to `MCPTools` as `elicitation_handler=ask_for_booking`. The handler receives `message`, `response_type`, `params` and FastMCP’s `context`. Check for `ElicitRequestFormParams` before reading `requested_schema`. A URL request has no form.

- Return a dictionary or an instance of `response_type` to accept.
- Return `ElicitResult(action="decline")` or `ElicitResult(action="cancel")` to refuse. The server chooses how to respond.
- Use `arun` to keep live output from redrawing the console prompt. The booking examples allow 300 seconds for the call, including typing time. The default read timeout is 10 seconds.
- A synchronous handler runs in a thread. If the call times out, `input()` may keep waiting and its answer will be dropped. An asynchronous handler can be cancelled with the call.
- With your own `session`, register the callback on the session. Passing `elicitation_handler` alongside `session` is unsupported.

A handler can accept an optional fifth, keyword-compatible `run_context=None` parameter. A question pushed over the shared legacy connection in these examples has no reliable run identity. Handle `None` even for a team member. Calls made outside an Agno run can also lack context. Agno can associate a question with a run when using `InputRequiredResult`, tasks or a run-specific HTTP connection through `header_provider`.

## Pause and continue

[pause_server.py](pause_server.py) returns an `InputRequiredResult` on the 2026-07-28 protocol. With `pause_on_elicitation=True`, Agno uses `protocol_mode="auto"`. It pauses the run with a user input requirement and saves the request state. The [terminal form handler](_trip_form.py) collects one round of answers at a time. The examples use separate SQLite files under `tmp/` in your working directory.

1. Inspect each active requirement. A workflow nests the executor’s questions in `step_requirements`. A team records which member asked.
2. Pass answers to `provide_user_input()`, or call `reject()` to decline every question in the current round. A REST client can send `"confirmation": false`.
3. Call `acontinue_run()` with the same run ID, session ID and updated requirements. Keep going while the response is paused. The server may have another question.

Agno converts values when no information would be lost. For example, `"4"` can become an integer and `"2.5"` cannot. If validation fails, the same field comes back with a reason in its description. The invalid answer stays on the client. Optional fields can be left empty. When simultaneous forms use the same name, Agno prefixes the ID with the question ID, such as `origin.city`. The original name remains in the description.

The form can specify choices, string lengths, numeric limits and formats such as `email`, `uri`, `date` and `date-time`. For a titled choice such as `First (q1)`, either the value or an unambiguous title works.

The server must still recognize the saved request state when the answer arrives. FastMCP’s default lifetime is ten minutes. Keep the process running for these examples. A separate client with access to the same database can continue a stored run only while the server still accepts the state. Continuing cannot replace the saved tool arguments or request state.

The pause option requires asynchronous continuation and a server that supports `InputRequiredResult`. It cannot be combined with a handler, `enable_tasks`, `session` or explicit legacy mode. The client advertises form and link support. If negotiation falls back to the legacy protocol, Agno cancels a pushed question with a warning. A question inside a Parallel step or an unsupported form type returns a tool error.

## Answer forms in AgentOS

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
