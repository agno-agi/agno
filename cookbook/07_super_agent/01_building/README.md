# Build an agent or delegate a review

Follow the [chapter setup](../README.md#start-locally) and set `OPENAI_API_KEY`. Sending messages to Super Agent or running a coding review can incur charges. Stop each server before moving on.

## Build a budget helper

[build_agents.py](build_agents.py) gives Platform Builder a model, a calculator and three functions for working with JSON and CSV.

```bash
python cookbook/07_super_agent/01_building/build_agents.py
```

In another terminal, create a helper and ask Super Agent to use it.

```bash
curl -sS http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=sam' -F 'session_id=budget' -F 'stream=false' \
  -F 'message=Create a calculator agent named Budget Helper.'
curl -sS http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=sam' -F 'session_id=budget' -F 'stream=false' \
  -F 'message=Run Budget Helper. What is 15% of 240?'
```

Look for a call to Budget Helper and the result 36. Check the tool calls if you get an answer without the new agent.

## Ask about local source and hosted docs

[source_and_docs.py](source_and_docs.py) points the source tools at [the quickstart](../00_quickstart/). Super Agent can send file contents to the model and query Agno's hosted documentation through MCP. Keep private files out of the example directory.

```bash
python cookbook/07_super_agent/01_building/source_and_docs.py
```

From another terminal, ask for a detail from the file and a recommendation from the docs.

```bash
curl -sS http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=sam' -F 'session_id=source' -F 'stream=false' \
  -F 'message=Read goals.py. Where does it store Goals? Check the Agno docs for how to add knowledge.'
```

Compare the database path with [goals.py](../00_quickstart/goals.py). Look for a separate documentation lookup.

## Delegate a shipping review

[delegate_review.py](delegate_review.py) registers Claude and Codex as engineers. Both can read a temporary copy of the [shipping project](../../06_coding_agents/data/sample_project/). The prompt names the engineer you choose. The working directory alone does not isolate files.

Follow the [Claude](../../06_coding_agents/01_claude/) and [Codex](../../06_coding_agents/02_codex/) SDK setup instructions. Both the manager and the engineer can make paid requests. Run one command from the repository root.

```bash
python cookbook/07_super_agent/01_building/delegate_review.py codex
```

To ask Claude instead, replace `codex` with `claude`. Look for a call to the selected engineer and an explanation of why the $100 order ships for free. Check the answer by [running the shipping project](../../06_coding_agents/).
