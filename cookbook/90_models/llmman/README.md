# Llmman

Use [Llmman](https://github.com/llmmanorg/llmman) to serve a local model.
These scripts use the OpenAI-compatible endpoint at `http://127.0.0.1:17434/v1`.
They need no OpenAI API key. The news example sends a search query to external
websites.

## Start the model server

Install the Llmman CLI, then pull and serve the same model ID the examples use.
The first command downloads the model. Leave the second command running.

```bash
llmman pull qwen3:0.6b-q4_K_M
llmman serve qwen3:0.6b-q4_K_M
```

If you change the server address with `LLMMAN_HOST`, set the matching
`base_url` on `Llmman` in the script. Only one server can bind to a port
at a time. Stop it with Ctrl+C when finished.

## Run the examples

Use another terminal at the repository root with a Python environment active.
Only the news example needs `ddgs`. Change the lighthouse setting in the
basic script to try another story.

```bash
uv pip install -U agno openai ddgs
python cookbook/90_models/llmman/basic.py
python cookbook/90_models/llmman/structured_output.py
python cookbook/90_models/llmman/tool_use.py
```

| Example | What to look for |
| --- | --- |
| [Basic](basic.py) | The same prompt runs twice. The first story prints when complete and the second streams as it arrives. |
| [Structured output](structured_output.py) | A validated `MovieScript` prints as JSON. The script stops if the answer fails validation. |
| [News search](tool_use.py) | A model with tool support can request up to three articles in one search. Check the URL in the answer. The script reports when the model skips the tool. |

On Windows, set `PYTHONIOENCODING=utf-8` if your terminal cannot display
the model's output.
