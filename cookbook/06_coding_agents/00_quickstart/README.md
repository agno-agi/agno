# Review the shipping policy

The shop has three [sample orders](../data/sample_project/orders.json). Start with the $100 order. Then ask the agent to read the code and explain all three fees.

Follow the [shared setup](../README.md#set-up-agno), then choose the [Claude SDK](../01_claude/) or [Codex SDK](../02_codex/). Use the same provider for both steps. Run the commands from the repository root. Model calls can incur charges.

## Ask about the threshold

The first script includes the whole policy in the prompt.

| Provider | Command |
| --- | --- |
| Claude | `python cookbook/06_coding_agents/00_quickstart/claude_basic.py` |
| Codex | `python cookbook/06_coding_agents/00_quickstart/codex_basic.py` |

Look for free shipping at $100, a run ID and a completed status. Change the order to $99 and expect an $8 fee.

## Read the project

This time the prompt gives the agent two filenames. It needs to look up the rule in [shipping.py](../data/sample_project/shipping.py) and match it to the orders.

| Provider | Command |
| --- | --- |
| Claude | `python cookbook/06_coding_agents/00_quickstart/claude_tools.py` |
| Codex | `python cookbook/06_coding_agents/00_quickstart/codex_tools.py` |

Compare the tool calls and result previews with the answer. Claude gets the Read tool. Codex can issue local commands in read-only mode and cannot request elevated permissions. A working directory alone does not isolate files. Use the bundled project.

Run the same calculation directly to check the answer.

```bash
python cookbook/06_coding_agents/data/sample_project/shipping.py
```

```text
small: $8
boundary: $0
large: $0
```

Next, compare what the SDK returns in [Claude](../01_claude/claude_native_sdk.py) or [Codex](../02_codex/codex_native_sdk.py). Both use the question from the first step.
