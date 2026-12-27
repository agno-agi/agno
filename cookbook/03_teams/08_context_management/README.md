# Team context management

Give the team leader fresh information with `context`. In [turn_context.py](turn_context.py), the leader reads the blocker count from the current session and includes it in the task it gives the writer.

```python
def project_status(session_state):
    return f"Atlas has {session_state['blockers']} open release blockers."


team = Team(members=[writer], context=project_status)
team.print_response("Write a release update.", session_state={"blockers": 3})
```

The context message belongs to the leader's run. Members can have their own context. Include relevant details in a delegated task when a member needs them.

Use a string, a synchronous function, or an async function with `arun()`. A function can request `team`, `run_input`, `run_context`, `session` and `session_state` by name. Agno sends the context after history and before the current user message. See [Agent context](../../02_agents/02_context_management/README.md) for parameter choices, error handling, provider-managed history and prompt caching.

If a tool pauses for confirmation, Agno leaves the context message out of the saved run. When you resume it with `continue_run()` or `acontinue_run()`, Agno runs the lookup again and sends the result before the original message. If that lookup fails, the call raises and the run stays paused. Other continuations, such as a follow-up `input` on a finished run or a retry of a failed one, send no context message. A provider that manages conversation history is not sent the new message and may still have the earlier context.

To try the blocker lookup, set `OPENAI_API_KEY` in an activated environment and run the example from the repository root. Leader and member calls can incur charges.

```bash
uv pip install -e libs/agno openai
python cookbook/03_teams/08_context_management/turn_context.py
```

## Set the time or introduce the team

Run these examples from the repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Use fictional data. OpenAI calls, including delegations and summaries, can incur charges.

```bash
uv pip install -e libs/agno openai tzdata
python cookbook/03_teams/08_context_management/datetime_format.py
python cookbook/03_teams/08_context_management/introduction.py
```

[Date and time](datetime_format.py) provides the leader with the current time in New York. Compare it with the proposed meeting time 30 minutes later. The team has no calendar access.

[Introduction](introduction.py) prints the saved conversation. The first assistant message opens the session once. It gives the newsletter request context and does not enforce a topic restriction.

## Compact a team conversation

[Compare four compaction examples](compaction/). Summarize earlier turns, follow compaction events, set a separate limit for one member or search the original messages.

## Compare examples with earlier tool calls

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data. Any session data here lasts only for the current process.

```bash
uv pip install -e libs/agno openai
```

[few_shot_learning.py](few_shot_learning.py) · Give a support team examples of when to troubleshoot and when to escalate. Compare a first request with a follow-up that names a troubleshooting step. Change the sample replies and look for the new style.

```bash
python cookbook/03_teams/08_context_management/few_shot_learning.py
```

[filter_tool_calls_from_history.py](filter_tool_calls_from_history.py) · Limit the delegation calls replayed from earlier team requests. Each delegation is a tool call by the leader. With one delegation per request, expect one earlier call in the third context and three in storage. Try a limit of zero.

```bash
python cookbook/03_teams/08_context_management/filter_tool_calls_from_history.py
```

## Compare ways to guide the leader

Run from the repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Model requests can incur charges, including member calls. Use fictional data.

```bash
uv pip install -e libs/agno openai
python cookbook/03_teams/08_context_management/additional_context.py
python cookbook/03_teams/08_context_management/custom_system_message.py
python cookbook/03_teams/08_context_management/location_context.py
```

[Add Context to a Team](additional_context.py) · The leader substitutes `{role}` and `{region}` with the supplied dependencies. Try changing the region to APAC. The leader chooses what to include in a delegated task.

[Write a Team System Message](custom_system_message.py) · A custom `system_message` replaces the generated system message. Put the team name, member ID and coaching goal directly in the prompt. Use ordinary `instructions` when you want Agno to assemble the team context.

[Give a Team Local Time and Location](location_context.py) · The default uses Chicago time and a city in the question. It makes no IP lookup. To opt in, `--detect` uses ipify and sends your public IP to ip-api.com over plain HTTP. The team can include the returned city, region and country in the prompt sent to OpenAI. The timezone stays America/Chicago. The example has no live weather feed.

## Share an earlier answer in the same run

### [share_member_interactions.py](share_member_interactions.py)

Watch the profile lookup before Billing answers. The support code should travel in the shared interaction. The question itself contains no code. Only share data each member is allowed to see. To share information across runs, compare [session history](../06_session/).

```bash
python cookbook/03_teams/08_context_management/share_member_interactions.py
```
