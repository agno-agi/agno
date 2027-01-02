# mcp/elicitation/url_mode

Pause the agent's run when an MCP tool asks the user to open a link instead of filling in a form (URL elicitation), then continue it.

## Files

- `link_server.py`: a local MCP server whose `connect_calendar` tool asks the user to sign in on a web page. It serves that page itself on `http://127.0.0.1:8765` (`LINK_SERVER_PORT` to change it) and reports the calendar connected only once the page was submitted.
- `link_run.py`: an agent whose run pauses on the link and continues once the user chooses Continue or Decline.
- `link_agentos.py`: the same agent served by AgentOS, to see how the AgentOS UI shows the pause.
- `team_link_run.py`: the same tool on a member of a team: the link pauses the team's run, and the reply is routed back to the member.
- `team_link_handler.py`: the same tool on a member of a team, answered in code by `elicitation_handler`: the handler shows the link and returns accept or decline, and nothing pauses.
- `workflow_link_run.py`: the same tool on a workflow step's agent: the link pauses the workflow, and the reply is routed back to the step.
- `workflow_link_handler.py`: the same tool on a workflow step's agent, answered in code by `elicitation_handler`: nothing pauses.

## How it works

A tool can ask the user to open a link instead, to finish a step on the server's own page such as a sign-in or a payment (URL elicitation). The run pauses with a `url_action` requirement:

```python
for requirement in response.active_requirements:
    if requirement.needs_url_action:
        for link in requirement.tool_execution.url_requests:
            print(link["message"], link["url"])
        requirement.confirm()  # or requirement.reject()
```

- `confirm()` asks the tool to retry. The server, not Agno, decides whether the step is complete, and may ask again: in `link_run.py`, continuing before pressing Connect on the page asks for the same link again.
- `reject()` declines the links, as it declines a form; the server is told. A REST client sends `"confirmation": true` or `"confirmation": false`, as for a confirmation. Leaving the requirement unanswered (closing the prompt) keeps the run paused.
- All the links of one round come in one requirement. A round that asks for a link and a form together, or for a link that is not `http(s)`, returns an error to the model instead. A link, then a form in the next round, works.
- Agno shows the link and never opens it: the user opens it.
- The AgentOS UI and Slack do not show links yet. In the UI the run shows as paused with nothing to answer; in Slack the pause gets a label and no card. Answer it through the API instead, with `"confirmation": true` or `"confirmation": false`.
- Only on the 2026-07-28 protocol. A server on the older protocol that answers with the `-32042` URL-elicitation-required error is not handled yet.

See the parent [README](../README.md) for `pause_on_elicitation` and form pauses.

## Run

```bash
python cookbook/91_tools/mcp/elicitation/url_mode/link_run.py
```

```bash
python cookbook/91_tools/mcp/elicitation/url_mode/workflow_link_run.py
```

```bash
python cookbook/91_tools/mcp/elicitation/url_mode/workflow_link_handler.py
```

```bash
python cookbook/91_tools/mcp/elicitation/url_mode/link_agentos.py
```

Then connect `http://localhost:7777` at https://os.agno.com, open Calendar Agent, and ask "Connect my calendar."

```bash
python cookbook/91_tools/mcp/elicitation/url_mode/team_link_run.py
```

```bash
python cookbook/91_tools/mcp/elicitation/url_mode/team_link_handler.py
```

Requires `OPENAI_API_KEY`.
