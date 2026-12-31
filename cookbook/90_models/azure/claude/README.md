# Claude on Azure Foundry

The [Anthropic Foundry client](https://platform.claude.com/docs/en/build-with-claude/claude-in-microsoft-foundry) uses Claude’s Messages API. Run from the repository root in an activated Python environment. Requests can incur charges.

Deploy Claude Sonnet 4.6 in Foundry. The examples assume the deployment name is `claude-sonnet-4-6`. If you chose another name, change `id` to match. Set `ANTHROPIC_FOUNDRY_API_KEY` and either `ANTHROPIC_FOUNDRY_RESOURCE` (the resource name) or `ANTHROPIC_FOUNDRY_BASE_URL` (the endpoint).

```bash
uv pip install agno anthropic
python cookbook/90_models/azure/claude/basic.py --stream
```

Watch the two-sentence mystery unfold. Remove `--stream` to print the completed answer. Add `--async` to use the async client. Both flags work with [tool_use.py](tool_use.py).

## Search for news

The model can send queries to external search providers. Check the dates and links for each rail story. Try another country.

```bash
uv pip install ddgs
python cookbook/90_models/azure/claude/tool_use.py --async --stream
```

## Try adaptive thinking

Choose a deployment with adaptive thinking. Check the timetable against the 3 pm end time. The workshop should start at 12:55 pm. Try changing the break length.

```bash
python cookbook/90_models/azure/claude/thinking.py
```
