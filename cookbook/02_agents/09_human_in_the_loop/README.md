# Human review and input

Start with [the local approval example](side_effecting_tool_approval.py). Its fixed model requests the same action twice. The first request is rejected and the second adds one item to an in-memory list. No credentials are needed.

```bash
.venvs/demo/bin/python cookbook/02_agents/09_human_in_the_loop/side_effecting_tool_approval.py
```

## Try a decision

Run the examples from the repository root in the demo environment. For the remaining scripts set `OPENAI_API_KEY`. Model calls can incur charges. Use sample answers because the model can see the values you provide. Each run starts a new in-memory SQLite database.

Confirmation defaults to **no**. Enter `y` to allow one call. The Hacker News and web search examples contact their services only after approval. The MCP example connects to the Agno documentation server at startup to discover tools and asks before searching.

```bash
.venvs/demo/bin/python cookbook/02_agents/09_human_in_the_loop/confirmation_required.py
```

Use the same command with a filename below. Install `httpx` for Hacker News, `ddgs` for web search and `mcp` and `fastmcp` for MCP.

| Example | What to try |
| --- | --- |
| [Review a Hacker News lookup](confirmation_required.py) | Enter `y` to fetch the headlines or press Enter to decline. Try both decisions and compare the results. |
| [Review two sources independently](confirmation_advanced.py) | Approve the club notes and decline the web search. Reverse the decisions on a second run. Only approved material should appear in the summary. |
| [Confirm a documentation search through MCP](confirmation_required_mcp_toolkit.py) | The default server uses `search_agno`. To use Docs Agent v2, set `DOCS_MCP_URL` to its `/mcp` endpoint for `search_docs`. The agent exposes only the selected search tool. Approve the query or press Enter to decline. |
| [Require confirmation for a toolkit](confirmation_toolkit.py) | Review the proposed search terms. Press Enter to decline. News search is disabled so the model has no second search tool. |
| [Review changes to a watchlist](confirmation_with_session_state.py) | Compare the empty list before the decision with the list after resuming. Approve once and decline once in separate runs. |
| [Provide a tool result from the application](external_tool_execution.py) | Look for `receipts.csv` in the names supplied by the application. The tool takes no path or command from the model. |
| [Mix automatic and external tools](mixed_external_and_regular_tools.py) | Watch the local UTC clock run automatically. The application supplies a sample time zone during a pause. Change it to `Europe/London` and compare the date and time. |
| [Collect a missing recipient](user_input_required.py) | Enter `casey@example.com`. The subject and body come from the agent. The application supplies the recipient. |
| [Let an agent ask for missing fields](user_input.py) | Use `Workshop` and `casey@example.com` for the missing fields. Try adding the subject to the prompt so only the recipient is missing. |
| [Collect a choice and multiple selections](user_feedback.py) | Enter a number for the destination and a comma-separated list for activities. Try a number outside the displayed range first. |

The draft tools return previews without sending mail. The external file example uses the [bundled sample folder](../../99_docs/sdk/setup/data/). It shares filenames with the model.

See [approvals](../10_approvals/) to store a decision for a separate reviewer.

## Review a research brief

[Inspect a draft](approve_research_brief.py) before a simulated publication. Type `y` to approve or press Enter to decline. Nothing is published.

```bash
python cookbook/02_agents/09_human_in_the_loop/approve_research_brief.py
```
