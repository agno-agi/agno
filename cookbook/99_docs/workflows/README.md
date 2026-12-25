# Workflows in the documentation

[Blog generator](blog_generator.py) moves a class-based workflow into a single function step. The function reads up to two stable releases from the five most recent Agno releases on GitHub. It sends an excerpt of each to OpenAI and appends source links to the draft. GitHub rate limits and OpenAI charges apply. Nothing is published.

From the repository root, set `OPENAI_API_KEY` and run the following in an activated environment.

```bash
uv pip install -U "agno[openai]" httpx
python cookbook/99_docs/workflows/blog_generator.py
```

Look for the draft and its sources, then `Using the saved draft.` The second run uses the same topic and session, so it skips both requests. Change the second session ID to see a fresh draft. This costs another request to each service. The in-memory cache disappears on exit.

Compare the [workflow migration guide](https://docs.agno.com/other/workflows-migration) with the [standalone Python function](../../04_workflows/01_basic_workflows/03_function_workflows/function_workflow.py) for a workflow without session state.
