# Human decisions in team runs

A member can pause a team while a person reviews a proposed tool call or supplies missing information. Inspect the active requirements, record the decision and resume the same run.

## Prerequisites

- Load `OPENAI_API_KEY` (for example, with `direnv allow`).
- Use `.venvs/demo/bin/python` to run cookbook examples.
- Most examples persist paused runs to SQLite files under `tmp/`.
  `team_tool_confirmation_stream.py` uses PostgreSQL instead. Start the local
  database with `./cookbook/scripts/run_pgvector.sh` before running it.
- `confirmation_required_async.py`, `confirmation_rejected.py`,
  `confirmation_required_with_dependencies.py`, and `team_tool_confirmation.py`
  configure no database. They pause and resume within a single process, so the
  paused run is not recoverable after the script exits.

## Try a decision

Install `agno`, `openai` and `sqlalchemy` and set `OPENAI_API_KEY`. Run from the repository root. Model requests may incur charges. Use fictional inputs because the model receives the tool results. Neither example calls an external stock, search or booking service.

[Confirm a watchlist change](confirmation_required_with_dependencies.py) and see which tickers remain. Enter `y` to remove the proposed symbol or press Enter to decline. Only the in-memory list changes. Rerun with the other decision. The caller supplies the same sample owner in `dependencies` on start and resume.

```bash
python cookbook/03_teams/20_human_in_the_loop/confirmation_required_with_dependencies.py
```

[Collect dinner preferences](multi_round_user_input.py) over two pauses. Try `Sam`, `Italian` and `$20`. An empty answer stops the script. If the model requests a third pause, the script raises an error. The script removes its temporary SQLite file on exit.

```bash
python cookbook/03_teams/20_human_in_the_loop/multi_round_user_input.py
```

Each prompt depends on the model calling the tool. Both examples check member status as well as team status, since the leader can finish even if a member failed.

## Files

- `confirmation_required.py` - Confirm or reject a member tool call.
- `confirmation_required_async.py` - Confirm a member tool call asynchronously.
- `confirmation_required_stream.py` - Confirm a member tool call while streaming.
- `confirmation_required_async_stream.py` - Confirm a member tool call with async streaming.
- `confirmation_required_with_dependencies.py` - Preserve caller dependencies when an async member run resumes.
- `confirmation_rejected.py` - Reject a member tool call and continue the team run.
- `confirmation_rejected_stream.py` - Reject a member tool call while streaming.
- `user_input_required.py` - Collect required user input for a member tool.
- `user_input_required_stream.py` - Provide required user input while streaming.
- `multi_round_user_input.py` - Handle multiple member pause and resume cycles.
- `external_tool_execution.py` - Return an externally produced result to a member tool.
- `external_tool_execution_stream.py` - Execute a member tool externally while streaming.
- `team_tool_confirmation.py` - Confirm a tool attached directly to the Team.
- `team_tool_confirmation_stream.py` - Confirm a Team-level tool while streaming with PostgreSQL persistence.
