# Team sessions

## Choose who can see a previous turn

These three examples use an in-memory SQLite database. Run from the repository root with `OPENAI_API_KEY` set. OpenAI calls can incur charges. Only share data each member is allowed to see.

```bash
uv pip install -e libs/agno openai sqlalchemy
```

### [route_with_history.py](route_with_history.py)

The second request refers to Tokyo without naming it. The leader should supply the guide with the city and forecast. Both tools use fictional data.

```bash
python cookbook/03_teams/06_session/route_with_history.py
```

### [team_history.py](team_history.py)

Introduce Mira in German and ask for the name in Spanish. Set `add_team_history_to_members=False` to see what changes.

```bash
python cookbook/03_teams/06_session/team_history.py
```

### [member_history.py](member_history.py)

The German speaker introduces Mira and the Spanish speaker introduces Luis. Ask for each name again. Compare this with the shared history in [team_history.py](team_history.py).

```bash
python cookbook/03_teams/06_session/member_history.py
```

## Compare stored messages with history in the prompt

[Team history](persistent_session.py) runs the same conversation twice. In the first session the leader sees only the new question. In the second the leader gets up to three previous runs. Both sessions save messages in PostgreSQL. Delegating a fact lookup to the astronomer can add a tool message.

Use a disposable PostgreSQL database and set `OPENAI_API_KEY`. Requests from the leader and member can incur charges. The default database is the [local PostgreSQL container](../../scripts/run_pgvector.sh) on port 5532. To use a different database, set `TEAM_DB_URL` privately. Each execution uses fresh session IDs and leaves the conversations in the database.

```bash
uv pip install -e libs/agno openai sqlalchemy "psycopg[binary]"
python cookbook/03_teams/06_session/persistent_session.py
```

Look for a nonzero saved message count in both sessions. The second follow-up should name Neptune. Change the planet and check which reply follows the change.

## Find an earlier trip

The [session search](search_past_sessions.py) example uses the team leader to look up a travel note. It stores the sessions in memory for one run. Set `OPENAI_API_KEY` first. Model requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/03_teams/06_session/search_past_sessions.py
```

The team leader handles the lookup directly. Look for a search and a read for Maya, then an empty search for Leo. Try a second note in the hotel conversation and ask about that stay.

## Follow a conversation across requests

Run from the repository root with an activated virtual environment. Set `OPENAI_API_KEY` privately. Use fictional data. Each script sends requests to OpenAI, including any calls a team delegates. These requests can incur charges.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/06_session/chat_history.py
python cookbook/03_teams/06_session/metadata_resolution.py
python cookbook/03_teams/06_session/share_session_with_agent.py
```

These three scripts start with a fresh in-memory database.

- [Chat history](chat_history.py) prints both caption requests and replies. The second request includes just one eligible earlier message. Change `num_history_messages` to compare what the leader can see.
- [Metadata resolution](metadata_resolution.py) shows the team default, a saved tier and a request override. The synchronous calls on `returning` keep the saved theme and the default channel. The asynchronous call uses a new session. In this version, `Team.arun()` resolves metadata before reading the session, so it cannot demonstrate the saved layer.
- [Share a session with an agent](share_session_with_agent.py) passes Tokyo from a planner to a team, then asks the planner to recall the team’s suggestions. The forecast and activities are local samples. Try another city.

The examples that replay earlier messages use `OpenAIResponses(store=False)` on the participants reading history. This lets Agno supply the history without chaining the request to a stored provider response.

## Follow a delegation through nested teams

Use the same setup. Each script starts a new session and retains its own SQLite database in `tmp/` under the script’s name. Routing is a model decision, so check the printed member names before interpreting the answer.

```bash
python cookbook/03_teams/06_session/nested_team_history.py
python cookbook/03_teams/06_session/nested_team_deep_history.py
```

[Research and writing](nested_team_history.py) routes a trial result to Research, an unrelated announcement to the Writer, then asks Research for the original numbers. Look for 50 and 35 minutes in the last reply.

[Support escalation](nested_team_deep_history.py) passes a fictional case through Support, Escalation and Experts. The first nested team can reuse its earlier tasks. Look for both 12 seconds and 200 milliseconds in the final task it sends to the next team. A deeper team may receive only the task, even with history enabled. No agent has access to a live database server.

## Name a team session or reuse a summary

Run from the repository root in the demo environment with `OPENAI_API_KEY` set. Use fictional details. These scripts call OpenAI and may incur charges. Summaries require additional requests.

[session_summary.py](session_summary.py) · The team can use the first turn’s summary when planning another activity. Read the summary after each reply and try `--async` for asynchronous runs and retrieval.

```bash
python cookbook/03_teams/06_session/session_summary.py
```

[session_options.py](session_options.py) · The team uses a session cache while it drafts two book club announcements. Compare stored messages with the text in the chat history. Pass `--generate` to request a name from the model instead of setting one manually.

```bash
python cookbook/03_teams/06_session/session_options.py
```

## Compare summaries with delegated history

Run from the repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Model requests can incur charges, including member calls. Use fictional data. These two examples keep sessions in memory within one process.

```bash
uv pip install -e libs/agno openai
python cookbook/03_teams/06_session/custom_session_summary.py
python cookbook/03_teams/06_session/nested_team_history_to_members.py
```

[Customize Team Session Summaries](custom_session_summary.py) · `SessionSummaryManager` uses a separate `gpt-5-mini` call to update the summary. With `add_session_summary_to_context=True`, the next request in the same session can refer to the saved plan. Compare the topics after adding rollout milestones.

[Give a Nested Team Its Own History](nested_team_history_to_members.py) · `add_team_history_to_members=True` passes a text rendering of prior runs as part of the delegated task. The sub-team sees history scoped to its ID. Look for Research after each answer to confirm that the leader chose the whole sub-team. This mechanism does not generate a summary. Try another starting number.
