# Run a LangGraph train guide

Start with [the station board](langgraph_time_travel.py). This graph uses a local timetable and in-memory checkpoints. All station data in these examples is fictional. Run from the repository root in an activated environment.

```bash
uv pip install -e libs/agno langgraph
python cookbook/93_frameworks/langgraph/langgraph_time_travel.py
```

After looking up Kyoto and Osaka, the program finds the checkpoint just before the Kyoto lookup. Replay runs the original step again. Fork replaces the first message using its ID and runs the same step with a different destination.

```text
Kyoto leaves from platform 3.
Osaka leaves from platform 5.
Replay: Kyoto leaves from platform 3.
Fork: Tokyo leaves from platform 8.
```

Change the fork destination to Osaka. The replay should still show Kyoto, and the fork should now show platform 5.

## Use a model and tools

Set `OPENAI_API_KEY` before running the next examples. These send questions and tool results to OpenAI and can incur charges.

```bash
uv pip install langchain-openai sqlalchemy
python cookbook/93_frameworks/langgraph/langgraph_basic.py
```

Substitute a filename in the command above. Run the session examples from the same directory as the other commands. Each creates a new session and keeps its SQLite database under `tmp/`.

| Example | What to check |
| --- | --- |
| [Stream a tip](langgraph_basic.py) | Watch one graph node produce a reply about changing trains. |
| [Save a conversation](langgraph_session.py) | The second turn should recall one day in Kyoto. Check for two runs in `rail_guide.db`. |
| [Call two tools](langgraph_tools.py) | The Kyoto train leaves at 10:15 and costs 600 yen. Follow the edge back to the chatbot after the tool calls. |
| [Reuse a destination](langgraph_tools_session.py) | The fare question leaves out Osaka. Look for 11:30 and 900 yen, then compare the tool names saved for each turn in `ticket_desk.db`. |

## Serve a graph

Use the [one-node server](../agent_os/langgraph_agent.py) with the [AgentOS instructions](../agent_os/) or try [web search with PostgreSQL](langgraph_session_agentos.py) after reading the [search setup](../README.md#persistence-and-servers).
