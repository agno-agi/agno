# Harness agents as team members

An Agno leader delegates tasks to coding agents and a writer. Start with a shipping policy. Does an order of exactly $100 qualify for free shipping?

Follow the [Claude setup](../claude-agent-sdk/README.md) and set `OPENAI_API_KEY` for the leader and writer. For examples with Codex, also follow the [Codex setup](../codex/README.md). Model calls can incur charges.

From the repository root, run the first example in your activated environment.

```bash
python cookbook/06_coding_agents/harness_teams/claude_member.py
```

Look for a proposed test where `shipping_fee(100)` returns `0`. On the second turn, check whether Claude remembers that case. The script uses a temporary copy of the [sample project](../sample_project/README.md) and deletes that copy and its SQLite database when it exits.

## Cookbooks

| Example | What to look for |
|---|---|
| [claude_member.py](claude_member.py) | A Claude engineer proposes a test. An Agno writer explains the result. A follow-up asks the engineer to recall the case. |
| [codex_member.py](codex_member.py) | Codex reads the original sample project. The team reuses the Codex thread and SQLite file in `harness_teams/tmp` across runs. |
| [mixed_team.py](mixed_team.py) | Claude proposes tests for a $100 order and a negative subtotal. Codex checks them and a writer summarizes the review. |
| [team_agentos.py](team_agentos.py) | Serve the mixed team and its members individually. |
| [sandboxed_member.py](sandboxed_member.py) | Ask the engineer to save and update a note across two team turns in Docker. |
| [sandboxed_team_agentos.py](sandboxed_team_agentos.py) | Run that team through a durable PostgreSQL queue. |

The local review examples give Claude only the Read tool and configure Codex for read-only access with approvals denied. They return suggestions as text. A working directory cannot isolate a local SDK. Use a disposable development environment with no sensitive files.

## Serve the team locally

```bash
python cookbook/06_coding_agents/harness_teams/team_agentos.py
```

In another terminal, send a request to the loopback server.

```bash
curl http://127.0.0.1:7777/teams/mixed-team/runs \
  -F session_id=shipping -F stream=false \
  -F message='Propose a test for the $100 threshold in shipping.py, review it and summarize.'
```

The response should explain the test and its expected result. You can also address `/agents/claude-engineer/runs` and `/agents/codex-reviewer/runs` directly. To build the app in Python, use `create_agent_os().get_app()`. Keep this unauthenticated server on loopback. Stop it with Ctrl+C to release its temporary project and database.

## Carry a file across Docker turns

Use a local Docker daemon and an isolated development PostgreSQL database. Export `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` for Claude inside the container. The leader also needs `OPENAI_API_KEY`. Follow the [Docker setup](../sandbox/README.md) and start the local database only if needed.

```bash
python cookbook/06_coding_agents/sandbox/build_image.py --tag agno-sandbox:local
./cookbook/scripts/run_pgvector.sh
python cookbook/06_coding_agents/harness_teams/sandboxed_member.py
```

Claude gets Read and Write inside Docker. It writes `handoff.txt` and then updates it in the same session. Check for Bluebird, “check shipping” and “check returns” in the second answer. The examples retain state in PostgreSQL and checkpoints in `~/.agno/sandbox/checkpoints`. Use `AGNO_SANDBOX_DB_URL` for another database, `AGNO_SANDBOX_IMAGE` for another runtime image or `AGNO_SANDBOX_SUBNET` if the default subnet overlaps an existing network.

For a queued request, start the Docker team server with `python cookbook/06_coding_agents/harness_teams/sandboxed_team_agentos.py`. Submit a new job from another terminal and replace `RUN_ID` in the second command with the returned run ID.

```bash
curl http://127.0.0.1:7777/teams/sandboxed-team/runs \
  -F session_id=release-demo -F background=true -F stream=false \
  -F message='Save a handoff note for Bluebird in release.txt and report its name.'
curl 'http://127.0.0.1:7777/teams/sandboxed-team/runs/RUN_ID?session_id=release-demo'
```

Repeat the second request until the job finishes. Stop the server with Ctrl+C. The local checkpoint directory works for one host. Multiple replicas need a checkpoint store they can all access.

## How membership works

- **Sessions.** A team runs every member under the team's session id, and that session row belongs to the team. A harness member keeps its native conversation (the Claude session id, the Codex thread id) in a session of its own named `<team session id>:<member id>`, so two harness members of one team never share a conversation and the team's session is never overwritten. The member's runs are stored by the team, in the team session, like any other member's.
- **Continuity.** A later turn of the same team session resumes the member's own conversation, so a follow-up delegated to the same member can refer to its earlier work. Give the leader `add_history_to_context=True` so it remembers earlier turns too; without it the leader may answer a follow-up itself.
- **Input.** The leader delegates a task as text. With `determine_input_for_members=False` the team forwards its own input instead; a `Message` or a list of messages is turned into text, since the harnesses take text.
- **Sandboxed members.** A member with `sandbox=` runs every delegated turn in its own computer. Its computer binding, checkpoints and native conversation live in its own member session, so the team's session is never bound to one member's computer and two sandboxed members of a team each get their own; files the member writes carry over to its next turn, on a warm computer or one restored from its checkpoint. The sandbox records each turn as a run of the member session under its own id, `<member run id>.sandbox`; the team stores the member's result in the team session under the id it assigned, with a pointer to the sandbox's run in `metadata.sandbox.run_id`. Cancelling the team run cancels the member's sandbox turn and releases its session. A sandboxed member takes the same run options a served sandboxed agent does; the native-only options a team hands its members are not forwarded. AgentOS applies its startup checks (Postgres, a checkpoint store every replica can read under a durable queue) to sandboxed members of served teams at any depth.
- **Member settings.** `role` and `description` are shown to the leader. Team settings that only apply to native agents, such as knowledge filters and `send_media_to_model`, are accepted and have no effect on a harness member.

## Not yet supported

- Saving a team with harness members as a Studio component: the harness members are not serialized.
- If a member's native conversation cannot be resumed, for example on another machine without Claude's database-backed transcript store, it starts a new conversation without the team history; the leader still passes the context it chooses in the task.
