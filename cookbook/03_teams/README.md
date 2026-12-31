# Teams

[Plan a workshop](00_quickstart/basic_coordination.py) with a planner and a writer. The planner divides 45 minutes into activities. The writer turns that agenda into an invitation. Watch what the leader passes from one to the other.

Run from the repository root with an activated environment and `OPENAI_API_KEY` set. The leader and each member can make paid requests.

```bash
uv pip install -e libs/agno openai
python cookbook/03_teams/00_quickstart/basic_coordination.py
```

To explore without a model key, [inspect model inheritance](13_run_control/model_inheritance.py) or [list the tools available to the leader](02_tools/async_toolkit_context.py).

## Choose a section

### Build a team

- [00_quickstart](00_quickstart/) — Build an invitation, route a question or gather advice from two clubs.
- [01_modes](01_modes/) — Compare coordination, routing, broadcast and tasks.
- [02_tools](02_tools/) — Give members different tools and trace their calls.
- [03_structured_input_output](03_structured_input_output/) — Validate input, stream a result or get a typed answer.

### Work with context and knowledge

- [04_knowledge](04_knowledge/) — Search a shared collection, filter results and update a playbook.
- [05_memory](05_memory/) — Decide when the team should save and retrieve memories.
- [06_session](06_session/) — Compare shared and private history, persistence and session search.
- [07_streaming](07_streaming/) — Follow the leader’s answer and individual member events.
- [08_context_management](08_context_management/) — Choose what each member sees and summarize older turns.
- [09_context_compression](09_context_compression/) — Compress long tool results before sending them to the leader.
- [10_reasoning](10_reasoning/) — Combine a policy lookup and a calculation to budget a workshop.
- [11_learning](11_learning/) — Carry decisions, plans and preferences across conversations.

### Control execution and retrieval

- [12_hooks](12_hooks/) — Check inputs and outputs or observe a stream.
- [13_run_control](13_run_control/) — Inspect inherited models, cache replies, retry and cancel runs.
- [14_distributed_rag](14_distributed_rag/) — Split retrieval across members and compare ranked results.
- [15_search_coordination](15_search_coordination/) — Coordinate searches across different sources.
- [16_dependencies](16_dependencies/) — Pass runtime values to the leader, members and tools.
- [17_fallback_models](17_fallback_models/) — Choose backup models for different provider errors.

### Handle user input and inspect results

- [18_guardrails](18_guardrails/) — Check messages for sensitive information and prompt injection.
- [19_multimodal](19_multimodal/) — Give members audio, images and video.
- [20_human_in_the_loop](20_human_in_the_loop/) — Pause for approval, information or an external action.
- [21_state](21_state/) — Share session state across members and nested teams.
- [22_metrics](22_metrics/) — Compare usage across a run, its members and a session.

### Recover and revisit runs

- [23_checkpointing](23_checkpointing/) — Recover a run after a crash or an interrupted tool call.
- [24_remote_agents](24_remote_agents/) — Delegate part of a task to an agent on another server.
- [25_regenerate](25_regenerate/) — Ask for a new answer to the last question.
- [26_time_travel](26_time_travel/) — Resume a run from an earlier point or try a different path.
- [27_fork_session](27_fork_session/) — Branch a conversation while keeping the original intact.
- [28_result_offloading](28_result_offloading/) — Store long replies outside the leader’s conversation.
