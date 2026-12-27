# Give members different tasks

In the default mode, the leader writes individual assignments and combines the results. Start with the researcher and writer to follow one handoff.

## Run an example

From the repository root, activate a virtual environment and set `OPENAI_API_KEY`. Model calls by the leader and members can incur charges. The news and quote example contacts Hacker News and Yahoo Finance.

```bash
uv pip install -e libs/agno openai yfinance
```

### [research_and_write.py](research_and_write.py)

Pass a researcher's notes to a writer for a short explanation. Look for the research notes in the writing task. Try a different audience.

```bash
python cookbook/03_teams/01_modes/coordinate/research_and_write.py
```

### [with_tools.py](with_tools.py)

Delegate news and stock lookup to members with different tools. Look for a delegation per source. Change NVDA to another ticker. Market data can be delayed or unavailable.

```bash
python cookbook/03_teams/01_modes/coordinate/with_tools.py
```

### [structured_output.py](structured_output.py)

Combine two analysts’ findings in a typed company brief. Inspect the JSON fields for strengths and risks. Change the revenue concentration.

```bash
python cookbook/03_teams/01_modes/coordinate/structured_output.py
```

Compare with [broadcast](../broadcast/), where everyone receives the same question.

### [nested_teams.py](nested_teams.py)

Follow the pilot data from Research to Writing. Watch for the sample size and the unmeasured defect rate in the final brief.

```bash
python cookbook/03_teams/01_modes/coordinate/nested_teams.py
```
