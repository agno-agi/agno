# Human decisions in team runs

A team pauses when a member or the leader proposes a tool call that needs a decision. Inspect `active_requirements`, resolve each request and resume the same run. The model chooses whether to use a tool. If you see `No pause requested.`, the team answered directly.

## Try a decision

Run from the repository root in an activated virtual environment with `OPENAI_API_KEY` set privately. Use fictional inputs. Model calls, including delegations and resumed runs, can incur charges. The model receives your answers and tool results. The tools use sample data. They cannot send mail, change an account, make a reservation or deploy a service.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/20_human_in_the_loop/confirmation_required.py
```

[Review a weather lookup](confirmation_required.py). Check the proposed city, then enter `y` to let the member call its local tool. The sample forecast is cloudy and 21 °C. Rerun and press Enter to decline. The member receives your refusal in place of a forecast. For every confirmation prompt, only `y` or `Y` approves the displayed call. You can decide separately for each proposal.

## Compare member and leader tools

The release simulations show the same decision in several forms. Review each tool name and its arguments before responding.

| Try | What to look for |
| --- | --- |
| [Async member](confirmation_required_async.py) | The Release Assistant requests a production simulation. The team awaits `arun()` and `acontinue_run()`. |
| [Streaming member](confirmation_required_stream.py) | The team’s pause includes the member’s proposal. |
| [Async streaming member](confirmation_required_async_stream.py) | Consume both streams with `async for`. The prompt runs in a worker thread. |
| [Leader](team_tool_confirmation.py) | The leader owns `stage_release`. Its reviewer can only explain the sample checks. |
| [Streaming leader](team_tool_confirmation_stream.py) | Review the proposed service and environment, then follow the resumed reply. |

```bash
python cookbook/03_teams/20_human_in_the_loop/confirmation_required_async.py
python cookbook/03_teams/20_human_in_the_loop/confirmation_required_stream.py
python cookbook/03_teams/20_human_in_the_loop/confirmation_required_async_stream.py
python cookbook/03_teams/20_human_in_the_loop/team_tool_confirmation.py
python cookbook/03_teams/20_human_in_the_loop/team_tool_confirmation_stream.py
```

[Reject a request](confirmation_rejected.py) or [stream the refusal](confirmation_rejected_stream.py). Both callers always decline a simulated account removal. Look for the manager approval requirement. No terminal input is needed.

[Confirm a watchlist change](confirmation_required_with_dependencies.py) and see which tickers remain. Enter `y` to remove the proposed symbol or press Enter to decline. Only the in-memory list changes. The caller supplies the same sample owner in `dependencies` on start and resume.

```bash
python cookbook/03_teams/20_human_in_the_loop/confirmation_rejected.py
python cookbook/03_teams/20_human_in_the_loop/confirmation_rejected_stream.py
python cookbook/03_teams/20_human_in_the_loop/confirmation_required_with_dependencies.py
```

## Supply information or an external result

- [Trip brief](user_input_required.py) asks for a destination and budget. Try `Lisbon` and `900 euros`.
- [Flight draft](user_input_required_stream.py) shows the proposed destination and date. Enter a fictional passenger name such as `Sam Example`.
- [Dinner preferences](multi_round_user_input.py) collects a name, then cuisine and budget. Try `Sam`, `Italian` and `$20` over the two pauses.
- [Simulated delivery](external_tool_execution.py) shows a draft. Type a sample outcome such as `rejected by the test outbox`.
- [Virtual file listing](external_tool_execution_stream.py) gives the caller control of the result. Only the exact `reports` request gets two sample names. All other requests receive a refusal. The lookup never inspects local files or runs a shell command.

```bash
python cookbook/03_teams/20_human_in_the_loop/user_input_required.py
python cookbook/03_teams/20_human_in_the_loop/user_input_required_stream.py
python cookbook/03_teams/20_human_in_the_loop/multi_round_user_input.py
python cookbook/03_teams/20_human_in_the_loop/external_tool_execution.py
python cookbook/03_teams/20_human_in_the_loop/external_tool_execution_stream.py
```

A blank answer stops the trip, flight, dinner and delivery examples before submission.

## Resume the same run

A stream may include both member and team events. `show_stream()` waits for the team’s `RunPausedEvent`. The caller passes the same run ID, session ID and updated requirements to the continuation. The six streaming examples, the weather lookup, the delivery example and the trip brief store fresh sessions in `tmp/team_decisions.db`. SQLite retains the conversations and any submitted values. The dinner example uses a temporary SQLite database. The remaining examples resume in memory.

The examples check member status because a leader can finish after a member fails. Most scripts handle one pause and stop if another decision is needed. The dinner example handles two pauses. A previous approval never authorizes a new request.
