# Save and restore workflow steps

Each save example writes to its own SQLite file under `tmp/`, reloads that exact version and prints the restored steps. Reruns add versions. Activate the [demo environment](../../../../scripts/demo_setup.sh) from the repository root.

```bash
python cookbook/05_agent_os/34_components/workflows/save_custom_steps.py
```

Look for `[TRANSFORMED] Release notes [END]`. The registry supplies the executor by name after loading. Change the example text in the preview and rerun it. The saved version number should increase.

| Example | What survives the save |
| --- | --- |
| [Custom step](save_custom_steps.py) | Executor function that formats the previous step's output |
| [Condition](save_conditional_steps.py) | Topic evaluator and research tools |
| [Loop](save_loop_steps.py) | Stopping rule and a three-iteration limit |
| [Parallel](save_parallel_steps.py) | Hacker News and web search tools on separate branches |
| [Router](save_router_steps.py) | Selector and choices with their restored tools |

The previews need no API key. To run the entire workflow, set `OPENAI_API_KEY` and add `--run`. Live runs send prompts to OpenAI and can incur charges. The four research examples can also send queries to Hacker News and web search providers.

## Human review

Run these scripts without arguments to inspect the restored configuration. To try a live interaction with OpenAI, add the indicated arguments.

| Example | Argument | Try this |
| --- | --- | --- |
| [Confirmation](save_hitl_confirmation_steps.py) | `--run` | Decline processing to skip it and continue to the report |
| [User input](save_hitl_user_input_steps.py) | `--run` | Enter `formal`, `short` and `yes` |
| [Branch, loop and router](save_hitl_condition_loop_router.py) | `--run condition`, `--run loop` or `--run router` | Select `1,3` in the router to request research and a summary |

## Refer to an agent by ID

[Serve two code-defined agents](registry_agents_in_workflow.py) on localhost. Start only one AgentOS server at a time.

```bash
python cookbook/05_agent_os/34_components/workflows/registry_agents_in_workflow.py
```

Open [the agent registry](http://localhost:7777/registry?resource_type=agent) and look for `research-agent` and `writer-agent`. Keep these IDs stable across restarts. An unpinned workflow step resolves its agent from the registry first. A step pinned to a saved version checks the database first. Stop the server with Ctrl+C.
