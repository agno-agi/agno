# Run steps in order

Turn a list of commits into release notes. The reviewer selects changes that affect users. The writer receives that selection as input.

From the repository root, set `OPENAI_API_KEY` and run the example with the [demo environment](../../../../scripts/demo_setup.sh).

```bash
.venvs/demo/bin/python cookbook/04_workflows/01_basic_workflows/01_sequence_of_steps/sequence_of_steps.py
```

Both steps should include CSV export and the search fix. The test fixture change should disappear in the first step. Try adding a change that users will notice.

## Related examples

- [Sequence with functions](sequence_with_functions.py) shows synchronous and asynchronous execution.
- [Executor events](../../06_advanced_concepts/run_control/executor_events.py) shows how to stream workflow events.
- [Group steps](workflow_using_steps.py) or [nest groups](workflow_using_steps_nested.py) to reuse a sequence.
- [Pass a file](workflow_with_file_input.py) or [inspect session metrics](workflow_with_session_metrics.py).
