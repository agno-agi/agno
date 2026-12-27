# Stream a team response

Use the display methods for a formatted answer or read events to build your own display. The command line selects one streaming method per run.

## Run an example

From the repository root, activate a virtual environment and set `OPENAI_API_KEY`. Model calls by the leader and members can incur charges. These examples can contact Yahoo Finance, Hacker News and web search. Each run can trigger multiple requests.

```bash
uv pip install -e libs/agno openai ddgs yfinance
```

### [team_events.py](team_events.py)

Distinguish team delegation from member tool events in an async stream. Follow the delegation from the team to each member. The output prints team text from the first chunk onward.

```bash
python cookbook/03_teams/07_streaming/team_events.py
```

### [team_streaming.py](team_streaming.py)

Compare the same market data request across three streaming APIs. Try `sync`, `async` and `events`. The async display hides member responses while both tools still run. The events option prints the leader’s text as it arrives.

```bash
python cookbook/03_teams/07_streaming/team_streaming.py sync
```

```bash
python cookbook/03_teams/07_streaming/team_streaming.py async
```

```bash
python cookbook/03_teams/07_streaming/team_streaming.py events
```

Use the [task list](../01_modes/tasks/live_task_list.py) to follow individual assignments.
