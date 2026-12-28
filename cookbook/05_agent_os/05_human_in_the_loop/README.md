# Review a paused run

## Try a release review without a model key

Start [the release workflow](workflow_hitl.py) from the repository root in an activated environment. The workflow runs three local functions and saves a session in SQLite. Nothing gets deployed.

```bash
uv pip install -e "libs/agno[os,sqlite]" httpx
python cookbook/05_agent_os/05_human_in_the_loop/workflow_hitl.py
```

Use the same environment in a second terminal. Leave `AGENT_OS_BASE_URL` unset to use the local server. Run both commands to compare the two decisions.

```bash
python cookbook/05_agent_os/05_human_in_the_loop/workflow_hitl.py --demo
python cookbook/05_agent_os/05_human_in_the_loop/workflow_hitl.py --demo --decline
```

The client confirms the inspection, selects staging and prints the draft. Look for `Selected environment: staging` in both runs. The first finishes with `COMPLETED`. Declining the draft ends the second with `CANCELLED`.

Each example serves one unauthenticated app on `127.0.0.1:7777`. Keep it private and stop it with Ctrl+C before starting another. Use fictional inputs. Sessions persist under `tmp/`.

## Compare the decisions

- A tool can ask for confirmation, user input or a result from the client. Resolve the pending request and send it back to the run’s `/continue` route. A new tool call can pause the run again.
- `@approval(type="required")` stores a pending record. Resolve it through `POST /approvals/{approval_id}/resolve` or the Approvals page before continuing the run.
- `@approval(type="audit")` records the outcome of a decision. Put it on a tool that already requires confirmation, user input or external execution.

## Run the agent and team examples

Install `openai` and set `OPENAI_API_KEY` privately on the server. Each request can incur model charges. Start the script in one terminal and use the same file with `--demo` in another. The model may answer directly. Check the initial status before looking for a decision.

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

### Record a simulated key rotation

```bash
python cookbook/05_agent_os/05_human_in_the_loop/audit_record.py
```

In a second terminal, run the same file with `--demo` to decline or `--demo --approve` to accept. Each command uses paid model calls. Only a single request for the simulated search key can be approved. No key changes. Compare the two records in `tmp/agent_os_audit_approval.db` or look for `rejected` and `approved` in the terminal.

### Resolve a required deployment approval

```bash
python cookbook/05_agent_os/05_human_in_the_loop/with_approval_record.py
```

In a second terminal, run the same file with `--demo` to reject the simulated deployment or `--demo --approve` to allow it. The client checks that the proposed service is billing and the version is 2.4.1. It resolves that specific approval and then continues the run. Model calls can incur charges. No deployment happens. The approval remains in `tmp/agent_os_required_approval.db`.

See [`cookbook/04_workflows/08_human_in_the_loop`](../../04_workflows/08_human_in_the_loop)
for more ways to pause a workflow.
