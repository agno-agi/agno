# Cohere

From the repository root, activate a virtual environment and set `CO_API_KEY`. Model and embedding requests may incur charges.

```shell
uv pip install -e libs/agno cohere
```

Check your account has access to `command-a-03-2025` for text and `command-a-vision-07-2025` for images.

`basic.py` and `tool_use.py` run synchronously by default. Add `--async`, `--stream`, or both to select one mode per run.

```shell
python cookbook/90_models/cohere/basic.py
python cookbook/90_models/cohere/basic.py --async --stream
```

## Examples

Run each command from the repository root. Install any extra packages in its row with `uv pip install`.

| Command | Extra packages | What to check |
| --- | --- | --- |
| `python cookbook/90_models/cohere/basic.py` | — | Write a two-sentence story about a clock that stops at noon. Change the time and compare the ending. |
| `python cookbook/90_models/cohere/tool_use.py` | `ddgs` | Use `ddgs` to find a recent rail story in France. Open the cited source to check the date. |
| `python cookbook/90_models/cohere/structured_output.py` | — | Generate a mystery set in New York and print the validated movie pitch. Check the characters and ending. Add `--async` to await the result. |
| `python cookbook/90_models/cohere/image_agent.py` | — | Fetch a public Wikimedia photo before calling Cohere. Compare the two visual clues with the photo. |
| `python cookbook/90_models/cohere/image_agent_local_file.py` | — | Send the bundled receipt to the model. Compare the line items with the total. |
| `python cookbook/90_models/cohere/image_agent_bytes.py` | — | Read the same receipt as bytes and send it to the model. Check the total against the receipt. |
| `python cookbook/90_models/cohere/db.py` | `sqlalchemy` | Use a temporary SQLite database to carry a workshop location into the next turn. Check for the Cedar room at 10 am and two saved turns. |
| `python cookbook/90_models/cohere/knowledge.py` | `openai lancedb` | Set `OPENAI_API_KEY` for embeddings. Index a curry recipe in a temporary LanceDB directory. Check for an 11-minute simmer and lime zest off the heat. |
| `python cookbook/90_models/cohere/memory.py` | `sqlalchemy` | Save lunch preferences in one session and recall them in another. SQLite data lasts for this run. Memories and summaries may add model calls. |
| `python cookbook/90_models/cohere/retry.py MODEL_ID` | — | Replace `MODEL_ID` with a model available to your account. Add `--no-retries` to turn off Agno retries. SDK retry settings can still apply. |
