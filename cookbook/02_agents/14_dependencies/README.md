# Agent dependencies

Choose what to pass to a single run, what to share with the model and what
to look up inside a tool. Use the sample values below. A dependency can
end up in prompts, tool outputs or stored run data.

Run these commands from the repository root in an activated environment.
Set `OPENAI_API_KEY` first. Each example makes paid model requests.

```bash
uv pip install -e libs/agno openai httpx
python cookbook/02_agents/14_dependencies/dependencies.py
python cookbook/02_agents/14_dependencies/dependencies_on_run.py
python cookbook/02_agents/14_dependencies/runtime_dependencies.py
```

| Example | What to check |
| --- | --- |
| [Static value](dependencies.py) | Change the reader's name. The same value fills both the instructions and the question. |
| [One run](dependencies_on_run.py) | The question omits the reader profile and time budget. Change 15 minutes to five and compare the suggested exercise. |
| [Async callable](runtime_dependencies.py) | The function reads the current question and counts messages from the previous turn. Look for zero, then two. The session lives in memory for this process. |

## Choose what the model sees

```bash
python cookbook/02_agents/14_dependencies/dependencies_in_tools.py
python cookbook/02_agents/14_dependencies/dynamic_tools.py
python cookbook/02_agents/14_dependencies/dependencies_in_context.py
```

- [Profile tool](dependencies_in_tools.py) looks up the current reader through `RunContext`. Only the selected experience level is returned by the tool. Change `reader-1` to `reader-2` in the run or try an unknown ID. In a real service, derive the user ID from a verified identity and limit access to that user's records.
- [Dynamic tools](dynamic_tools.py) exposes the project lookup only while a project is selected. Both turns have the time tool. Disabling callable caching lets the second run rebuild the tool list after the selection is cleared.
- [Headlines](dependencies_in_context.py) makes up to four additional requests to the public Hacker News API. The agent receives the full resolved dependency dictionary in its user message. Expect up to three headlines. Unavailable stories are skipped and a failed request can leave the list incomplete.
