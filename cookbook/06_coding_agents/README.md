# Coding agents

A shop charges $8 for shipping until an order reaches $100. What should it charge on an order of exactly $100? Ask a coding agent, then check the answer against a running Python project.

## Start here

Run the [shipping project](data/sample_project/) from the repository root. This step uses only Python.

```bash
python cookbook/06_coding_agents/data/sample_project/shipping.py
```

The three orders cost $8, $0 and $0 to ship. The second order lands exactly on the threshold. Open [shipping.py](data/sample_project/shipping.py) to see why it qualifies.

Next, [ask Claude or Codex to review the same project](00_quickstart/). Each provider controls its own tools and conversation. Agno gives you a common way to run the agent, stream the answer and inspect the tool results.

### Set up Agno

Use Python 3.12 in a checkout of this repository. If you already have an environment with the dependencies, use it for all commands.

```bash
uv venv .venvs/harnesses --python 3.12
source .venvs/harnesses/bin/activate
uv pip install -e 'libs/agno[os,sqlite]'
```

Install and authenticate only the provider you want to use. The provider examples can make paid requests and send file contents to that provider. Use the included sample data and keep credentials out of the workspace.

## Choose a section

| Section | What you can try |
| --- | --- |
| [00 Quickstart](00_quickstart/) | Compare the answer to a policy question with a review that reads two files. |
| [01 Claude](01_claude/) | Compare the native SDK with Agno, serve the reviewer and fork a conversation at a tool call. |
| [02 Codex](02_codex/) | Inspect a read-only shell command, resume a thread and compact its history. |
| [03 Antigravity](03_antigravity/) | Run a managed agent, provide source files and inspect an environment snapshot. |
| [04 Teams](04_teams/) | Ask a team to delegate a code review and follow up with the same reviewer. |
| [05 Workflows](05_workflows/) | Run reviews in parallel or have a coding agent fix a failing test in a temporary copy. |
| [06 Sandbox](06_sandbox/) | Restore a checkpoint locally, then choose Docker or Amazon Bedrock AgentCore. |
| [07 Human in the loop](07_human_in_the_loop/) | Approve or reject a tool request in the chat while a turn is paused. |
| [08 Attachments](08_attachments/) | Inspect which files remain after two turns and compare the default cleanup with `--keep`. |
| [09 Coding engineers](09_coding_engineers/) | Have two reviewers inspect a public pull request and print a proposed patch. Read the cost and sandbox requirements first. |

To serve agents from several frameworks together, see the [framework quickstart](../93_frameworks/00_quickstart/).

## Inspect a saved review

Start the [Claude reviewer](01_claude/README.md#4-serve-the-same-review-through-agentos) or [Codex reviewer](02_codex/README.md#4-serve-the-same-review-through-agentos) and send the sample request in its guide. In another terminal, list the sessions, then replace `SESSION_ID` with the ID of your review.

```bash
curl -fsS 'http://127.0.0.1:7777/sessions?type=agent&page=1&limit=25'
curl -fsS 'http://127.0.0.1:7777/sessions/SESSION_ID?type=agent'
curl -fsS 'http://127.0.0.1:7777/sessions/SESSION_ID/runs?type=agent'
```

Look for `metadata.sdk` on each session and run. Its value is `claude-agent-sdk` or `codex`. Older records can supply the label through `agent_data.framework`. A missing label alone cannot distinguish a native agent from an older unlabelled record.

The two reviewer servers bind to loopback without authentication. Use `PORT` to change the port or `HARNESS_STATE_DIR` to change where SQLite saves the runs. The default directory is `tmp/harnesses/<provider>/`. Stop the server with Ctrl+C.

Agno's run history, the SDK conversation and the workspace have separate lifetimes. Claude can mirror transcript entries into its database session store. Codex stores the thread ID on the Agno session and keeps native files locally. If a native conversation is missing, the adapter can start another using stored history. Check the native session or thread ID when you need to verify continuity.

See the [test log](TEST_LOG.md) and [instructions for running the live checks](../93_frameworks/TEST_PROMPT.md). The [readiness tests](../../libs/agno/tests/integration/agents/harness_readiness/README.md) can spend money and disrupt services. Use a dedicated test environment.

## Adapter API changes for 3.2

Configure built-in adapters with keywords, for example `ClaudeAgent(name="Reviewer",
model="claude-sonnet-5-5")`. Positional constructor arguments are no longer accepted.
Related fields are grouped in the constructor signature.
This applies to Claude, Codex, LangGraph, DSPy and Antigravity. Python 3.9 remains
supported by the adapter layer; each native SDK has its own Python requirements.


The integration is identified by read-only `agent.sdk`, selected by the agent class.
For example, Claude uses `"claude-agent-sdk"` and Codex uses `"codex"`. Neither `sdk`
nor `framework` is a constructor option. `agent.framework` remains a compatibility
alias for reads; calls such as `ClaudeAgent(framework="claude-agent-sdk")` must
remove that argument and select the corresponding adapter class instead.
API metadata and new session metadata include both keys; existing transcript
storage namespaces and database columns keep their original names and values.

`print_response()` and `aprint_response()` return the final `RunOutput`, including
run ID, status and tools. Errors and cancellations are displayed explicitly and
raise by default. To inspect an unsuccessful result without raising:

```python
result = agent.print_response("Review the project", stream=True, raise_on_error=False)
print(result.status)
```

The async equivalent is `result = await agent.aprint_response(..., stream=True)`. Interactive
printing rejects `background=True`; call `arun(background=True)` directly for
background execution. Foreground streams yield event objects; background streams
yield SSE strings. With `yield_run_output=True`, either stream appends a terminal
`RunOutput`.

Media support depends on the adapter. See the [Claude](01_claude/claude_media.py)
and [Codex](02_codex/codex_media.py) examples for supported inputs.

Codex now accepts native `client_options` plus typed `thread_options` and
`turn_options`. The old `thread_kwargs` / `turn_kwargs` names are deprecated.
Explicit named settings take precedence over either form, including empty values
and `False`; callers that relied on conflicting raw overrides must update them.
Use `mcp_servers` for native MCP configuration. Codex input must be a string;
unsupported native input objects fail explicitly. See the
[Codex configuration guide](02_codex/README.md#configure-the-adapter-and-native-sdk).
