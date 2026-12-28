# Workflow component checks

## 28 December 2026 · Stored steps and code-defined agents

**PASS** In both environments all eight save scripts completed their previews using fresh SQLite files without provider keys. The registry endpoint included the research agent. No live research, human review or provider calls.

## 2026-12-24

Use `.venvs/demo/bin/python cookbook/05_agent_os/34_components/workflows/<file>` from the repository root. The offline checks used the demo interpreter and a disposable working directory with network connections blocked and no provider credentials. All nine files imported. Each save script ran twice, restoring versions 1 and 2. The extra checks used the reloaded workflows.

| File | Offline status | Observed result |
| --- | --- | --- |
| `save_conditional_steps.py` | PASS | The evaluator accepted “AI news” and rejected “train routes”. The Hacker News tool had a callable entry point |
| `save_custom_steps.py` | PASS | The restored executor produced `[TRANSFORMED] Release notes [END]` |
| `save_loop_steps.py` | PASS | The stopping rule continued on a short draft and stopped at 501 characters |
| `save_parallel_steps.py` | PASS | Restored both branches, with Hacker News and web search tools |
| `save_router_steps.py` | PASS | Restored the choice tools. The selector picked two steps for “AI news” and only web search for “train routes” |
| `save_hitl_condition_loop_router.py` | PASS | The condition and router paused before any model call. The router accepted Research and Summary. The loop kept its three-iteration limit |
| `save_hitl_confirmation_steps.py` | PASS | Restored the ProcessData confirmation and skip-on-rejection behavior in the saved configuration |
| `save_hitl_user_input_steps.py` | PASS | Paused with three restored fields and accepted a boolean for `include_examples` |
| `registry_agents_in_workflow.py` | PASS | In-process `GET /registry?resource_type=agent` returned 200 with the research and writer agents |

The interactive continuations, model calls, search providers and hosted workflow builder were not exercised. The [parent log](../TEST_LOG.md) records the recursive style checks.
