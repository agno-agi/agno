# Build an agent

Start with [a workshop announcement](00_quickstart/basic_agent.py). Change the audience, give the agent [instructions](00_quickstart/agent_with_instructions.py), then let it [look up a news story](00_quickstart/agent_with_tools.py).

Set `OPENAI_API_KEY` in your shell. Model calls can cost money. With the [demo environment](../../scripts/demo_setup.sh) installed, run this from the repository root.

```bash
.venvs/demo/bin/python cookbook/02_agents/00_quickstart/basic_agent.py
```

Look for Room 8 and the unchanged 10 AM start. Without a model key, [search two local articles](06_knowledge/#try-the-retriever-without-a-model) or [read part of a saved report](20_result_offloading/result_store.py).

## Choose a capability

Each section lists its own dependencies and commands. Start with the question closest to your project.

| I want to… | Examples |
| --- | --- |
| [Build my first agent](00_quickstart/) | Summarize an update, give instructions, search for news |
| [Control inputs and outputs](01_input_output/) | Validate requests, stream an answer, return a typed object |
| [Choose the context](02_context_management/) | Supply facts, examples and instructions for this run |
| [Add tools](03_tools/) | Select tools for each user, constrain arguments and limit calls |
| [Keep state between turns](04_state_and_session/) | Restore a session, update a list and inspect history |
| [Remember preferences](05_memory_and_learning/) | Recall details for a user in another session |
| [Search documents](06_knowledge/) | Index content, filter results and customize retrieval |
| [Check requests and responses](07_guardrails/) | Detect personal information and block unwanted output |
| [Run custom hooks](08_hooks/) | Prepare input and process results |
| [Ask a person for input](09_human_in_the_loop/) | Confirm an action, gather details or supply an external result |
| [Manage approvals](10_approvals/) | Review pending tool calls and keep an audit trail |
| [Work with media](11_multimodal/) | Use images, audio and video |
| [Try reasoning](12_reasoning/) | Compare reasoning models and tools |
| [Manage execution](13_advanced/) | Cache, compress, cancel or run work in the background |
| [Supply dependencies](14_dependencies/) | Share application data with tools and prompts |
| [Handle a provider failure](15_fallback_models/) | Select a backup for a retryable error and [reuse it across runs](15_fallback_models/sticky_fallback.py) |
| [Recover after an interruption](16_checkpointing/) | Resume a run from a saved tool batch |
| [Regenerate a response](17_regenerate/) | Produce another draft from the same question |
| [Rewind a run](18_time_travel/) | Continue from a message or fork the run |
| [Fork a session](19_fork_session/) | Continue with separate conversation histories |
| [Store large results](20_result_offloading/) | Search and read excerpts without repeating the entire payload |

See [Skills](../17_skills/) to share instructions, reference documents and scripts across agents and teams. For a complete project, browse [applications](../01_examples/).
