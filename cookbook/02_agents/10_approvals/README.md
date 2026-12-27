# Review an agent's tool calls

Try the [headline lookup](approval_basic.py) to see how a reviewer controls a tool call. The agent pauses, the script records your decision in SQLite and the agent resumes from that record.

Set `OPENAI_API_KEY` in your shell and use the [demo environment](../../../scripts/demo_setup.sh). Every example makes paid model requests. Only the two headline examples contact Hacker News, and only after you approve the lookup.

```bash
.venvs/demo/bin/python cookbook/02_agents/10_approvals/approval_basic.py
```

Press Enter to reject the lookup. Run it again and type `y` to fetch the headlines. Each run gets a fresh in-memory SQLite database. Use a persistent database if you need a reviewer to come back later.

The other scripts use sample reviewer decisions and simulated actions. Nothing is posted, deployed, transferred, printed on paper or sent by email.

## Resolve a pending request

`@approval(type="required")` creates a pending record before the tool runs. Use the paused run ID to look up that record. Pass `expected_status="pending"` to `update_approval` so a late reviewer cannot overwrite a decision. Resume with the original run and session IDs to load the saved decision.

- [Review a Hacker News lookup before it runs](approval_basic.py)
- [Review a Hacker News lookup before an async request](approval_async.py)
- [Edit a draft before approving a simulated delivery](approval_edit_args.py)
- [Resume an approval with a result from a simulated deployment](approval_external_execution.py)
- [Supply the missing recipient when reviewing a simulated payment](approval_user_input.py)
- [Show who approved a draft when a paused run resumes](approval_post_hook.py)
- [Review a deployment proposed by a team member](approval_team.py)
- [Review two pending drafts and prevent a second decision](approval_list_and_resolve.py)

## Record a decision after review

`@approval(type="audit")` records what happened after a requirement is resolved. The tool still pauses for confirmation, input or an external result. Pass the resolved requirements when you resume.

- [Inspect an audit record after async confirmation](audit_approval_async.py)
- [Compare audit records for an approved draft and a rejected draft](audit_approval_confirmation.py)
- [Record the result of a simulated external print job](audit_approval_external.py)
- [Record a reviewer’s choice of account in an audit flow](audit_approval_user_input.py)
- [Compare a blocking approval with an audit record](audit_approval_overview.py)

## Inspect the records

Filter `db.get_approvals` by `run_id`, `approval_type` or `status`. For a tool call with edited arguments, compare the original arguments in `requirements` with `resolution_data["tool_args"][tool_call_id]`. Only arguments already in the request can be changed.
