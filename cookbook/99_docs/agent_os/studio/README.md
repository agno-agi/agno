# Studio and CEL examples

Start with [a local release review](studio_review.py) or [compare two priorities](cel_priority.py) without a model key. The research and ticket examples use paid models.

Run from the repository root in an activated environment. See [server setup](../#run-a-server) for the local address and shutdown instructions.

## Try the Studio examples in Python

[Research a release](studio_research.py) with a single agent, then run the same question as part of a team. Set `OPENAI_API_KEY`. Requests to OpenAI can incur charges. Web searches and Hacker News requests go to external services. Use public information only.

```bash
uv pip install -e libs/agno openai ddgs httpx
python cookbook/99_docs/agent_os/studio/studio_research.py
python cookbook/99_docs/agent_os/studio/studio_research.py --team
```

Check the tag, date and link against the release page. In team mode look for both delegated tasks. A release can be absent from the ten stories, or a lookup can fail. Check the results before relying on the answer.

[Review breaking changes](studio_review.py) runs locally with just Agno. The workflow requests a migration review only for the boolean `True`. Compare the outcomes for a missing field and the string `"true"`. Use a required boolean input schema when a malformed request must stop the workflow.

```bash
python cookbook/99_docs/agent_os/studio/studio_review.py
```

## Studio and CEL

[Register a search toolkit](studio_search.py) on a separate development
PostgreSQL database. Set `AGENTOS_DEMO_DB_URL` to its `postgresql+psycopg` URL. Keep the API local.
Inspect `GET /registry` for `studio-db`, `websearch` and the Responses model.
Set `OPENAI_API_KEY` for model runs. Search queries go to external services.

```bash
uv pip install -e "libs/agno[os]" openai ddgs "psycopg[binary]"
python cookbook/99_docs/agent_os/studio/studio_search.py
```

[Compare priorities](cel_priority.py) without a key. Only 6 exceeds the
threshold of 5. Then [route tickets by their prefix](cel_routing.py) with
`OPENAI_API_KEY`. The latter example makes two model requests.

```bash
uv pip install -e "libs/agno[cel]" openai
python cookbook/99_docs/agent_os/studio/cel_priority.py
python cookbook/99_docs/agent_os/studio/cel_routing.py
```
