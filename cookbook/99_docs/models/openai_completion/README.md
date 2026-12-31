# OpenAI Chat Completions

Run these scripts from the Agno repository root in an activated environment. They teach the Chat Completions API. The `openai-chat:` provider selects that endpoint. For [OpenAI Responses](../../../90_models/openai/responses/README.md), use `openai:` instead.

Set `OPENAI_API_KEY` privately and use a project with access to `gpt-5.4-mini`. Model requests and embeddings can incur charges. Use sample data you can share with OpenAI. Each command runs independently.

## Compare the same prompt

```bash
python -m pip install -e libs/agno openai
python cookbook/99_docs/models/openai_completion/basic.py
python cookbook/99_docs/models/openai_completion/basic_stream.py
```

[Read the full answer](basic.py) or [print text as it arrives](basic_stream.py). Both ask for a two-sentence mystery. Change the setting and compare the stories.

## Reuse an answer or request a schema

```bash
python cookbook/99_docs/models/openai_completion/cache_response.py
python cookbook/99_docs/models/openai_completion/structured_output.py
```

[Cache a reply](cache_response.py) by running the same prompt twice with one temporary directory. The temporary directory disappears on exit. A short elapsed time alone cannot prove a hit. Try changing the second prompt.

[Ask for a typed movie pitch](structured_output.py) with a strict JSON Schema. Look for the nested rating. Add `--mode guided` to relax the schema or `--mode json` to request a JSON object. Each mode checks the resulting Pydantic type before printing the pitch.

## Give the model search tools

These scripts can send queries to search services and return search results to OpenAI. The bridge example sends a public image URL to OpenAI. Check cited links yourself. A model may skip a tool or return an incomplete answer.

```bash
python -m pip install ddgs
python cookbook/99_docs/models/openai_completion/tool_use.py
python cookbook/99_docs/models/openai_completion/image_agent.py
python cookbook/99_docs/models/openai_completion/reasoning_effort.py
```

- [News search](tool_use.py) asks for a recent story from France with its date and source.
- [Image input](image_agent.py) separates visible clues from news about the bridge. Try another public photo you can share.
- [Reasoning effort](reasoning_effort.py) requests a short comparison of two companies. Add `--effort low` or `--effort medium` to compare with `high`. Verify that your model accepts the selected effort.

## Use PostgreSQL

Set `COOKBOOK_DB_URL` to the SQLAlchemy URL of a disposable PostgreSQL database with the `postgresql+psycopg` driver. The account must be able to create the `chat_demo` schema and tables. These scripts leave records in the database. The recipe example requires the `vector` extension.

```bash
python -m pip install ddgs sqlalchemy "psycopg[binary]" pgvector pypdf
python cookbook/99_docs/models/openai_completion/storage.py
python cookbook/99_docs/models/openai_completion/knowledge.py
```

[Keep two turns together](storage.py) with one session ID. The agent can search the web. Check whether the follow-up refers to Canada and whether two turns were saved. Each invocation starts a fresh session.

[Ask about a recipe](knowledge.py) using a public PDF. Agno can download the PDF, send text to OpenAI for embeddings and store it in `chat_demo.thai_recipes`. The model receives retrieved excerpts with the question. Check the ingredients against the PDF. Ask about a second dish to reuse the same index.
