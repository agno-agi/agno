# Let an agent manage memory

From the repository root, use the [demo environment](../../../scripts/demo_setup.sh)
and set `OPENAI_API_KEY`. These examples send sample conversations and memories
to OpenAI. Extracting facts can incur additional charges. Each file-backed run
creates new profile IDs and leaves previous records in SQLite under `tmp/`.

```bash
python cookbook/14_memory/01_agents/automatic_memory.py
python cookbook/14_memory/01_agents/automatic_memory.py --without-context
```

[automatic_memory.py](automatic_memory.py) starts a fresh session for the same
user. Check whether the agent recalls hiking and whether the saved hobby changes
to soccer. With `--without-context`, the manager still saves facts but the agent
doesn't receive them in the new session.

## Compare three ways to control updates

- [agentic_memory.py](agentic_memory.py) asks the agent to remember painting, switch to drawing and forget the hobby. Check the stored list after each request. The database is temporary.
- [sports_preferences.py](sports_preferences.py) asks the manager to omit names. Inspect the saved facts before relying on this instruction for privacy.
- [travel_tools.py](travel_tools.py) combines explicit memory tools with web search. It sends queries to search providers. Check whether the itinerary reflects the saved interests and includes sources.

```bash
python cookbook/14_memory/01_agents/agentic_memory.py
python cookbook/14_memory/01_agents/sports_preferences.py
python cookbook/14_memory/01_agents/travel_tools.py
```
