# Team sessions

## Choose who can see a previous turn

Run from the repository root with an activated environment and `OPENAI_API_KEY` set. The leader and members can make paid requests. Use fictional data that each member is allowed to see. These first three examples keep their sessions in memory using SQLite.

```bash
uv pip install -e 'libs/agno[sqlite]' openai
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

## Compare storage with the history sent to the model

[Ask a planetarium team](persistent_session.py) about Neptune, then ask which planet you chose. The script repeats the conversation in a new session with history enabled. Both sessions use a temporary SQLite file that is removed on exit.

```bash
python cookbook/03_teams/06_session/persistent_session.py
```

Look for a nonzero saved message count in both sessions. Only the second follow-up includes the previous exchange. The leader should now be able to name Neptune. Change the planet and compare the replies.

To keep the sessions for inspection, set `TEAM_DB_URL` to a disposable PostgreSQL database and add `--postgres`. This writes to the `sessions` table using new session IDs on every run. Both conversations remain in the database.

```bash
uv pip install 'psycopg[binary]'
python cookbook/03_teams/06_session/persistent_session.py --postgres
```

## Find an earlier trip

The [session search](search_past_sessions.py) example uses the team leader to look up a travel note. It stores the sessions in memory for one run. This example uses async SQLite through `aiosqlite`.

```bash
python cookbook/03_teams/06_session/search_past_sessions.py
```

The team leader handles the lookup directly. Look for a search and a read for Maya, then an empty search for Leo. Try a second note in the hotel conversation and ask about that stay.

## Follow a conversation across requests

```bash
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

Summaries and generated names require extra model requests. The examples below use in-memory storage.

[session_summary.py](session_summary.py) · The team can use the first turn’s summary when planning another activity. Read the summary after each reply and try `--async` for asynchronous runs and retrieval.

```bash
python cookbook/03_teams/06_session/session_summary.py
```

[session_options.py](session_options.py) · The team uses a session cache while it drafts two book club announcements. Compare stored messages with the text in the chat history. Pass `--generate` to request a name from the model instead of setting one manually.

```bash
python cookbook/03_teams/06_session/session_options.py
```

## Compare summaries with delegated history

```bash
python cookbook/03_teams/06_session/custom_session_summary.py
python cookbook/03_teams/06_session/nested_team_history_to_members.py
```

[Customize Team Session Summaries](custom_session_summary.py) · `SessionSummaryManager` uses a separate `gpt-5-mini` call to update the summary. With `add_session_summary_to_context=True`, the next request in the same session can refer to the saved plan. Compare the topics after adding rollout milestones.

[Give a Nested Team Its Own History](nested_team_history_to_members.py) · `add_team_history_to_members=True` passes a text rendering of prior runs as part of the delegated task. The sub-team sees history scoped to its ID. Look for Research after each answer to confirm that the leader chose the whole sub-team. This mechanism does not generate a summary. Try another starting number.
