# Route a request to one member

When the leader routes a request, the chosen member answers directly. Each example sets `determine_input_for_members=False` so that the original question reaches that member. The model chooses who answers.

## Run an example

From the repository root, activate a virtual environment and set `OPENAI_API_KEY`. Model calls by the leader and members can incur charges.

```bash
uv pip install -e libs/agno openai
```

### [language_router.py](language_router.py)

Route a question by language and return the chosen member's reply directly. Listen for the same answer in three languages. Try asking in French to exercise the English default.

```bash
python cookbook/03_teams/01_modes/route/language_router.py
```

### [specialist_router.py](specialist_router.py)

Route a request to a single subject specialist. Check which specialist answers. Compare the result with a question about evaporation.

```bash
python cookbook/03_teams/01_modes/route/specialist_router.py
```

### [with_fallback.py](with_fallback.py)

Give a generalist the requests that fall outside two specialties. The second question should go to the generalist. Change it to a Python question.

```bash
python cookbook/03_teams/01_modes/route/with_fallback.py
```

Use [coordinate](../coordinate/) to combine multiple answers.
