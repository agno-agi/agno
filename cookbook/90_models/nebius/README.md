# Nebius Token Factory

Set `NEBIUS_API_KEY` and choose `NEBIUS_MODEL_ID` from the [model catalog](https://tokenfactory.nebius.com/). Check [function calling](https://docs.tokenfactory.nebius.com/ai-models-inference/function-calling) for web search and JSON schema support for structured output. The retry example takes a model ID on the command line.

Activate a Python environment at the repository root. Hosted requests can incur charges. Install the client and any extra packages listed for your example.

```bash
uv pip install -e libs/agno openai
python cookbook/90_models/nebius/basic.py
```

`basic.py` and `tool_use.py` stream one reply by default. Add `--async` to use the asynchronous client, `--no-stream` to wait for the full response, or both. Web search uses DDGS from your application and can require a second model call.

## Examples

| Command | Extra packages | What to try |
| --- | --- | --- |
| `python cookbook/90_models/nebius/basic.py` | — | Write a two-sentence story about a clock that stops at noon. Change the time and compare the ending. |
| `python cookbook/90_models/nebius/tool_use.py` | `ddgs` | Look for a recent rail story in France and open the cited source to verify the date. |
| `python cookbook/90_models/nebius/structured_output.py` | — | Generate a mystery set in New York and print the validated movie pitch. Check the characters and ending. Choose a model with JSON schema support. |
| `python cookbook/90_models/nebius/db.py` | `sqlalchemy` | Use a temporary SQLite database to carry a workshop location into the next turn. Check for the Cedar room at 10 am and two saved turns. |
| `python cookbook/90_models/nebius/knowledge.py` | `lancedb` | Set `OPENAI_API_KEY` for embeddings. Index a curry recipe in a temporary LanceDB directory. Check for an 11-minute simmer and lime zest off the heat. |
| `python cookbook/90_models/nebius/retry.py MODEL_ID` | — | Replace `MODEL_ID` with a model available to your account. Add `--no-retries` to turn off Agno retries. SDK retry settings can still apply. |
