# Human in the Loop

AgentOS has two related pause contracts:

- `@tool(requires_confirmation=True)`, `requires_user_input=True`, and
  `external_execution=True` create an ephemeral requirement on a persisted
  run. Resolve the returned tool or requirement and call that run's
  `/continue` route.
- `@approval(type="required")` creates a persistent database record as well as
  a pause. An administrator resolves it through `POST
  /approvals/{approval_id}/resolve` or the control-plane Approvals page before
  the run continues.

`@approval(type="audit")` is different again: it records the result of an
ephemeral HITL decision after resolution. It must decorate a tool that already
has one of the three HITL flags.

## Setup

From the repository root:

```bash
./scripts/demo_setup.sh
export OPENAI_API_KEY=your-key
```

Every server listens on port 7777. Start one at a time. Each file includes its
matching HTTP continuation client behind `--demo`.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Confirm an ephemeral agent tool and resend the updated `tools` payload. |
| `user_input.py` | Resolve two successive member-tool input pauses through a team's `requirements` payload. |
| `external_execution.py` | Simulate email delivery in the client, attach its result, and continue the team. |
| `with_approval_record.py` | List, resolve, and continue one persistent required approval. |
| `audit_record.py` | Decline or accept a simulated tool call and read back its audit record. |
| `team_approval.py` | Compare persistent approval tools owned by a team leader and a member agent. |
| `workflow_hitl.py` | Resolve pre-step confirmation, step user input, and post-step output review over HTTP. |

## Try a paused run

Start the server in one terminal with `OPENAI_API_KEY` set. Use the same file with `--demo` in another terminal. Each request starts a fresh session in SQLite under `tmp/` and can incur model charges. Stop the server with Ctrl+C before switching examples.

### Confirm a simulated billing restart

```bash
python cookbook/05_agent_os/05_human_in_the_loop/basic.py
```

In the second terminal, decline the first request, then approve a new one.

```bash
python cookbook/05_agent_os/05_human_in_the_loop/basic.py --demo
python cookbook/05_agent_os/05_human_in_the_loop/basic.py --demo --approve
```

The client reviews only the billing restart. It sends the decision through the agent's `tools` payload. No service is restarted.

### Answer a trip survey

Start [user_input.py](user_input.py). The team delegates the survey to a member. The client calls `provide_user_input` on open requirements and skips answers from earlier rounds. Look for Ada, the destination and a budget of 2500 USD.

```bash
python cookbook/05_agent_os/05_human_in_the_loop/user_input.py --demo
python cookbook/05_agent_os/05_human_in_the_loop/user_input.py --demo --destination Osaka
```

### Return a simulated mail receipt

Start [external_execution.py](external_execution.py). The client prints the message preview and calls `set_external_execution_result` with a local receipt. No email is sent. Change the subject and compare the preview.

```bash
python cookbook/05_agent_os/05_human_in_the_loop/external_execution.py --demo
```

### Compare approval owners

Start [team_approval.py](team_approval.py). Try the leader's release and the database specialist's change. Both are simulations. Add `--approve` to either command to approve a new request.

```bash
python cookbook/05_agent_os/05_human_in_the_loop/team_approval.py --demo
python cookbook/05_agent_os/05_human_in_the_loop/team_approval.py --demo --member
```

Compare the tool owner and decision. For a delegated tool, the record belongs to the member's run. The client resolves the matching record and continues the parent team. Inspect the decisions in `tmp/agent_os_team_approval.db`.

### Review a release without a model

```bash
python cookbook/05_agent_os/05_human_in_the_loop/workflow_hitl.py
```

In a second terminal, run the same file with `--demo`. The client confirms the inspection and selects staging. It prints the draft and accepts it. Try `--decline` to cancel at the last step. These local functions do not deploy anything.

### Record a simulated key rotation

```bash
python cookbook/05_agent_os/05_human_in_the_loop/audit_record.py
```

In a second terminal, run the same file with `--demo` to decline or `--approve` to accept. Each command uses paid model calls. Only a single request for the simulated search key can be approved. No key changes. Compare the two records in `tmp/agent_os_audit_approval.db` or look for `rejected` and `approved` in the terminal.

### Resolve a required deployment approval

```bash
python cookbook/05_agent_os/05_human_in_the_loop/with_approval_record.py
```

In a second terminal, run the same file with `--demo` to reject the simulated deployment or `--approve` to allow it. The client checks that the proposed service is billing and the version is 2.4.1. It resolves that specific approval and then continues the run. Model calls can incur charges. No deployment happens. The approval remains in `tmp/agent_os_required_approval.db`.

See [`cookbook/04_workflows/08_human_in_the_loop`](../../04_workflows/08_human_in_the_loop)
for the complete workflow HITL primitive matrix.
