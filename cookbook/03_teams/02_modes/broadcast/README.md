# Broadcast the same question

Each member can react independently. With `determine_input_for_members=False`, a broadcast forwards the original question. The leader brings the answers together. Use the async sweep to let member calls overlap.

## Run an example

From the repository root, activate a virtual environment and set `OPENAI_API_KEY`. Model calls by the leader and members can incur charges. The research sweep uses web search and Hacker News. The structured debate also requires `ANTHROPIC_API_KEY` and makes paid calls to Claude.

```bash
uv pip install -e libs/agno openai ddgs anthropic
```

### [01_basic.py](01_basic.py)

Compare three independent views of a change in customers. Compare the three independent answers with the leader’s experiment. Try replacing two schools with twenty.

```bash
python cookbook/03_teams/02_modes/broadcast/01_basic.py
```

### [02_debate.py](02_debate.py)

Moderate a debate on remote work. Read both arguments before the verdict. Change the number of time zones.

```bash
python cookbook/03_teams/02_modes/broadcast/02_debate.py
```

### [03_research_sweep.py](03_research_sweep.py)

Check a technical topic against two sources and an independent critique. The async broadcast lets members work concurrently. Compare the web reference with the five headlines and try a topic absent from the headlines.

```bash
python cookbook/03_teams/02_modes/broadcast/03_research_sweep.py
```

### [04_structured_debate.py](04_structured_debate.py)

Ask Claude and OpenAI to debate one proposal and return a structured verdict. Inspect the arguments and verdict as separate fields. Change the number of meeting days.

```bash
python cookbook/03_teams/02_modes/broadcast/04_structured_debate.py
```

Try [coordinate](../coordinate/) when one member needs another member’s findings.
