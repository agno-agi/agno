# Workflows

Build a release checklist with three Python functions. The first splits the task list, the second removes duplicates and the third adds a checkbox to each task. No API key is needed.

From the repository root with an activated environment, run

```bash
uv pip install -e libs/agno
python cookbook/04_workflows/00_quickstart/release_checklist.py
```

Check that “Review changes” appears once. Then try [writing release notes](00_quickstart/release_notes.py) with two agents or [filtering commits](00_quickstart/filter_changes.py) before a writer sees them. Both examples use OpenAI and can incur charges.

## Choose a workflow

| Section | What to try |
| --- | --- |
| [00_quickstart](00_quickstart/) | Compare Python steps and agents on a software release. |
| [01_basic_workflows](01_basic_workflows/) | Combine functions, agents and teams. Read an attached CSV and inspect step results. |
| [02_conditional_execution](02_conditional_execution/) | Run a step only when the input meets a condition. |
| [03_loop_execution](03_loop_execution/) | Repeat a step until the output meets a target. |
| [04_parallel_execution](04_parallel_execution/) | Start independent tasks together and combine their results. |
| [05_conditional_branching](05_conditional_branching/) | Route a support ticket to one or more handlers. |
| [06_advanced_concepts](06_advanced_concepts/) | Poll a background run, pass state between steps or reconnect to an event stream. |
| [07_cel_expressions](07_cel_expressions/) | Write conditions, loop exits and routing rules in Common Expression Language. |
| [08_human_in_the_loop](08_human_in_the_loop/) | Pause for a decision, edit a draft or retry a failed check. |

For a larger project, see [coding engineers](../06_coding_agents/09_coding_engineers/). That workflow uses Claude and Codex to review and update a pull request. See [workflow diagrams](assets/) for the figures used in the guides.
