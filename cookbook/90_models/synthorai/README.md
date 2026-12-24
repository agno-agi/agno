# Synthorai

Set `SYNTHORAI_API_KEY` for an account that can use `claude-opus-5` with function calling. Model requests can incur charges. Run from the repository root.

```sh
uv pip install agno openai ddgs
python cookbook/90_models/synthorai/tool_use.py
```

The agent can send a query to a news provider through DDGS. The tool requests up to five results from the past week. Check the publication dates and source links in the two summaries, then change the country.

See [basic.py](basic.py) for a prompt without tools.
