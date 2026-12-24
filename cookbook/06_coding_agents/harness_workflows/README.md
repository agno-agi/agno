# Harness agents as workflow steps

A workflow can pass a coding agent’s result to the next step, route a request or run independent reviews in parallel. Start with a shipping policy. Does an order of exactly $100 qualify for free shipping?

Follow the [Claude setup](../claude-agent-sdk/README.md) and set `OPENAI_API_KEY` for the Agno writer. For examples with Codex, also follow the [Codex setup](../codex/README.md). Model calls can incur charges.

From the repository root, run the first example in your activated environment.

```bash
python cookbook/06_coding_agents/harness_workflows/claude_step.py
```

Look for a proposed test where `shipping_fee(100)` returns `0`. On the second turn, check whether Claude remembers that case. The script uses a temporary copy of the [sample project](../sample_project/README.md) and deletes that copy and its SQLite database when it exits.

## Cookbooks

| Example | What to look for |
|---|---|
| [claude_step.py](claude_step.py) | A writer summarizes a test proposed by Claude. A follow-up asks Claude to recall the subtotal. |
| [parallel_review.py](parallel_review.py) | Claude and Codex review shipping.py in parallel. An editor combines their findings. |
| [router_step.py](router_step.py) | Send a shipping question to Codex, then route a suggested docstring change to Claude. |
| [loop_until_green.py](loop_until_green.py) | Let Claude edit and run tests until it reports success or reaches the iteration limit. See the precautions below. |
| [workflow_agentos.py](workflow_agentos.py) | Serve the proposal, review and summary steps as one workflow. |
| [sandboxed_step.py](sandboxed_step.py) | Save and update a note across two workflow runs in Docker. |

The local review examples give Claude only the Read tool and configure Codex for read-only access with approvals denied. They return suggestions as text. A working directory cannot isolate a local SDK. Use a disposable development environment with no sensitive files.

## Serve the workflow locally

```bash
python cookbook/06_coding_agents/harness_workflows/workflow_agentos.py
```

In another terminal, send a request to the loopback server.

```bash
curl http://127.0.0.1:7777/workflows/build-and-review/runs \
  -F session_id=shipping -F stream=false \
  -F message='Propose a test for the $100 threshold in shipping.py, review it and summarize.'
```

The response should explain the test and its expected result. You can also address `/agents/claude-engineer/runs` and `/agents/codex-reviewer/runs` directly. To build the app in Python, use `create_agent_os().get_app()`. Keep this unauthenticated server on loopback. Stop it with Ctrl+C to release its temporary project and database.

## Carry a file across Docker turns

Use a local Docker daemon and an isolated development PostgreSQL database. Export `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` for Claude inside the container. Follow the [Docker setup](../sandbox/README.md) and start the local database only if needed.

```bash
python cookbook/06_coding_agents/sandbox/build_image.py --tag agno-sandbox:local
./cookbook/scripts/run_pgvector.sh
python cookbook/06_coding_agents/harness_workflows/sandboxed_step.py
```

Claude gets Read and Write inside Docker. It writes `handoff.txt` and then updates it in the same session. Check for Bluebird, “check shipping” and “check returns” in the second answer. The examples retain state in PostgreSQL and checkpoints in `~/.agno/sandbox/checkpoints`. Use `AGNO_SANDBOX_DB_URL` for another database, `AGNO_SANDBOX_IMAGE` for another runtime image or `AGNO_SANDBOX_SUBNET` if the default subnet overlaps an existing network.

## Stop a loop after a passing test report

[loop_until_green.py](loop_until_green.py) copies the shipping project to a temporary folder. Claude can read and edit files and run `pytest -q`. Use a disposable development environment with pytest installed. Editing tests and executing them can run arbitrary code. A working directory alone does not isolate the SDK. Each iteration can incur model charges.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/harness_workflows/loop_until_green.py
```

Look for a corrected threshold of 100 in the final test. The loop stops when the engineer reports `ALL TESTS PASS` on its own final line or after three iterations. The condition checks the report. Inspect the pytest output to verify the result. The temporary project and database are discarded on exit.

## How a harness step works

- **Sessions.** A workflow runs every step under the workflow's session id, and that session row belongs to the workflow. A harness step keeps its native conversation (the Claude session id, the Codex thread id) in a session of its own named `<workflow session id>:<agent id>`, so the workflow's session is never overwritten and two different harness agents never share a conversation. The workflow stores the step's run with its other step runs, as it does for an Agno agent.
- **Continuity.** One harness agent keeps one conversation per workflow session. A later run of the same session, a later `Loop` iteration, or another step that uses the same agent resumes it, so the agent can refer to its earlier work. Use a separate agent, with its own id, for a step that should start fresh.
- **Parallel.** A conversation takes one turn at a time, so the same harness agent cannot run in two branches of a `Parallel`; the workflow refuses it when it is built.
- **Standalone runs.** The workflow passes its id on each step call instead of storing it on the agent. The same agent instance can also run on its own, for example when AgentOS serves it directly, and those runs are saved in their own sessions.
- **Sandboxed steps.** A step agent with `sandbox=` runs every turn in its own computer. Its computer binding, checkpoints and native conversation live in its own step session, and files it writes carry over to its next turn. The step session's metadata links it back to the workflow (`workflow_id`), as it does for a step without a sandbox. AgentOS applies its startup checks (Postgres, a checkpoint store every replica can read under a durable queue) to sandboxed harness agents in served workflows, at any depth, including members of a team used as a step.
- **Native-only settings.** Workflow settings that only apply to Agno agents, such as storage flags, have no effect on a harness step.

## Not yet supported

- Workflows saved as Studio components cannot reference a harness agent as a step yet.
- A harness step does not receive the workflow's run metadata; Agno agents read it from the run context, which harness agents ignore.
