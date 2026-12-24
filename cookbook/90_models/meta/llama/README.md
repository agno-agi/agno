# Meta Llama API with the native SDK

From the repository root, activate a virtual environment and set `LLAMA_API_KEY`. Model and embedding requests may incur charges.

```shell
uv pip install -e libs/agno llama-api-client
```

Check your account has access to `Llama-4-Maverick-17B-128E-Instruct-FP8`. Compare the same requests with the [OpenAI-compatible client](../llama_openai/README.md).

`basic.py` and `tool_use.py` run synchronously by default. Add `--async`, `--stream`, or both to select one mode per run.

```shell
python cookbook/90_models/meta/llama/basic.py
python cookbook/90_models/meta/llama/basic.py --async --stream
```

## Examples

Run each command from the repository root. Install any extra packages in its row with `uv pip install`.

| Command | Extra packages | What to check |
| --- | --- | --- |
| `python cookbook/90_models/meta/llama/basic.py` | — | Write a two-sentence story about a clock that stops at noon. Change the time and compare the ending. |
| `python cookbook/90_models/meta/llama/tool_use.py` | `yfinance` | Use `yfinance` to get an AAPL quote. Prices may be delayed. Change the ticker and compare the result. |
| `python cookbook/90_models/meta/llama/structured_output.py` | — | Generate a mystery set in New York and print the validated movie pitch. Check the characters and ending. |
| `python cookbook/90_models/meta/llama/image_input_file.py` | — | Send the bundled receipt to the model. Compare the line items with the total. |
| `python cookbook/90_models/meta/llama/image_input_bytes.py` | — | Read the same receipt as bytes and send it to the model. Check the total against the receipt. |
| `python cookbook/90_models/meta/llama/image_search.py path/to/landmark.jpg` | `ddgs` | Replace the path with a public landmark JPEG you can share. The agent sends it to Meta and searches the web for a dated news story if it identifies the landmark. Check the cited source. |
| `python cookbook/90_models/meta/llama/db.py` | `sqlalchemy` | Use a temporary SQLite database to carry a workshop location into the next turn. Check for the Cedar room at 10 am and two saved turns. |
| `python cookbook/90_models/meta/llama/knowledge.py` | `openai lancedb` | Set `OPENAI_API_KEY` for embeddings. Index a curry recipe in a temporary LanceDB directory. Check for an 11-minute simmer and lime zest off the heat. |
| `python cookbook/90_models/meta/llama/async_knowledge.py` | `openai lancedb` | Await both indexing and the response. Set `OPENAI_API_KEY` for embeddings. Index a curry recipe in a temporary LanceDB directory. Check for an 11-minute simmer and lime zest off the heat. |
| `python cookbook/90_models/meta/llama/memory.py` | `sqlalchemy` | Save lunch preferences in one session and recall them in another. SQLite data lasts for this run. Memories and summaries may add model calls. |
| `python cookbook/90_models/meta/llama/metrics.py` | — | Compare the tool request and answer token counts with the run total. The tool reports 14 seats and the booking uses six. Change the booking size and check the answer. |
