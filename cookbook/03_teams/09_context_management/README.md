# context management

Give the team leader fresh information with `context`. In [turn_context.py](turn_context.py), the leader reads the blocker count from the current session and includes it in the task it gives the writer.

```python
def project_status(session_state):
    return f"Atlas has {session_state['blockers']} open release blockers."


team = Team(members=[writer], context=project_status)
team.print_response("Write a release update.", session_state={"blockers": 3})
```

The context message belongs to the leader's run. Members can have their own context. Include relevant details in a delegated task when a member needs them.

Use a string, a synchronous function, or an async function with `arun()`. A function can request `team`, `run_input`, `run_context`, `session` and `session_state` by name. Agno sends the context after history and before the current user message. See [Agent context](../../02_agents/03_context_management/README.md) for parameter choices, error handling, provider-managed history and prompt caching.

If a tool pauses for confirmation, Agno leaves the context message out of the saved run. When you resume it with `continue_run()` or `acontinue_run()`, Agno runs the lookup again and sends the result before the original message. If that lookup fails, the call raises and the run stays paused. Other continuations, such as a follow-up `input` on a finished run or a retry of a failed one, send no context message. A provider that manages conversation history is not sent the new message and may still have the earlier context.

## Prerequisites

- Load environment variables (for example, OPENAI_API_KEY) via direnv allow.
- Use .venvs/demo/bin/python to run cookbook examples.
- Some examples require additional services (for example PostgreSQL, LanceDB, or Infinity server) as noted in file docstrings.

## Files

- [turn_context.py](turn_context.py) - Give the leader the current project status.

- few_shot_learning.py - Demonstrates few shot learning.
- filter_tool_calls_from_history.py - Demonstrates filter tool calls from history.
- introduction.py - Demonstrates introduction.
- additional_context.py - Demonstrates additional_context and resolve_in_context.
- custom_system_message.py - Demonstrates custom system message and system message role.
- datetime_format.py - Demonstrates custom datetime format in team context.
- location_context.py - Demonstrates location and timezone context.
- compaction/team_compaction.py - Keep a long conversation with a Team in the context window with `compaction`, and fold now with `team.compact()`.
- compaction/team_compaction_events.py - Stream `TeamCompactionStarted` / `TeamCompactionCompleted` and show what was reclaimed.
- compaction/team_compaction_searchable_archive.py - Let the team leader search the history that was compacted away.
- compaction/team_compaction_members.py - Compact a member's own history with a `compaction` on the member.

## Compare examples with earlier tool calls

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data. Any session data here lasts only for the current process.

```bash
uv pip install -e libs/agno openai
```

[few_shot_learning.py](few_shot_learning.py) · Give a support team examples of when to troubleshoot and when to escalate. Compare a first request with a follow-up that names a troubleshooting step. Change the sample replies and look for the new style.

```bash
python cookbook/03_teams/09_context_management/few_shot_learning.py
```

[filter_tool_calls_from_history.py](filter_tool_calls_from_history.py) · Limit the delegation calls replayed from earlier team requests. Each delegation is a tool call by the leader. With one delegation per request, expect one earlier call in the third context and three in storage. Try a limit of zero.

```bash
python cookbook/03_teams/09_context_management/filter_tool_calls_from_history.py
```
