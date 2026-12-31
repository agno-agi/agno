# Model guides

These guides have their own runnable examples. For the rest of the provider examples, see [Model Providers](../../90_models/README.md).

Run the commands from the Agno repository root in an activated environment. The providers can charge for requests.

## Ask about the same file twice

The file input pages each link to one primary script in the [documentation index](../INDEX.md). For a second question about the same document, try one of these optional examples. Uploads, model requests, search and storage can incur charges. Use a dedicated test project and files you can share.

- [Reuse a Gemini file](../../90_models/google/gemini/reuse_uploaded_file.py) with `--reuse files/ID`. Use `--path` for a temporary upload. The script leaves existing uploads alone. See the [Gemini setup](../../90_models/google/gemini/README.md).
- [Search an indexed PDF](../../90_models/openai/responses/pdf_file_search.py) with `--index-pdf` and a local recipe PDF. The example creates an OpenAI upload and vector store, then attempts to remove both. Check the project if cleanup is unconfirmed. See the [Responses setup](../../90_models/openai/responses/README.md).

Inspect the options without sending a request.

```bash
python cookbook/90_models/google/gemini/reuse_uploaded_file.py --help
python cookbook/90_models/openai/responses/pdf_file_search.py --help
```

## Use OpenAI Chat Completions

The [Chat Completions guides](openai_completion/) use the `openai-chat:` provider. Start with a single answer or a stream, then try local caching, search, image input, reasoning effort, structured output or PostgreSQL. For the OpenAI Responses API, use [the provider examples](../../90_models/openai/responses/README.md).

## Choose a model and cache a response

Install `openai` and set `OPENAI_API_KEY` for these examples.

```bash
python cookbook/99_docs/models/model_string.py
python cookbook/99_docs/models/team_models.py
python cookbook/99_docs/models/response_cache.py
python cookbook/99_docs/models/response_cache.py --stream
```

The first script sends a single question to GPT-6.1 Terra. The team asks a GPT-5.4 mini researcher for a finding, then Terra explains it. Try changing just the member model.

The cache example repeats a prompt and prints both answers and elapsed times. Each invocation starts in a new temporary directory and removes the local files on exit. A complete stream can be replayed. Timing alone cannot establish a cache hit.

## Reuse a Claude response

Set `ANTHROPIC_API_KEY` for Claude Sonnet 4.6. The first request sends the story prompt to Claude. Agno stores the response in a temporary directory and can reuse it for the second identical prompt. The directory disappears when the script exits.

```bash
python -m pip install -e libs/agno anthropic
python cookbook/99_docs/models/claude_response_cache.py
```

Compare the stories and elapsed times. Timing alone cannot prove a cache hit. Set `cache_response=False` to try two independent model calls.

## Compare JSON mode and JSON Schema with Mercury 2

Set `INCEPTION_API_KEY` for a Mercury 2 endpoint. Start in JSON mode. The response must validate as a movie pitch before the script prints it.

```bash
python -m pip install -e libs/agno openai
python cookbook/99_docs/models/mercury_output_modes.py
```

If your endpoint supports native JSON Schema, send the same prompt with the schema attached. This makes a separate request. Check that both replies contain a title, a setting, a character list and a plot.

```bash
python cookbook/99_docs/models/mercury_output_modes.py --schema
```

## Try Gemini with a photo or an image stream

Set `GOOGLE_API_KEY` and leave `GOOGLE_GENAI_USE_VERTEXAI` unset for these Gemini API examples. Use an account with access to the selected models. Requests, searches, embeddings and image generation can incur charges.

```bash
python -m pip install -e libs/agno google-genai ddgs
python cookbook/99_docs/models/gemini_image_search.py
python cookbook/99_docs/models/gemini_image_stream.py
```

The [photo example](gemini_image_search.py) downloads a public image and sends it to Gemini. The agent can send search queries to external services. Check the landmark against the photo and follow the link to verify visiting hours. Replace the URL if needed with a public photo you can share.

The [streaming example](gemini_image_stream.py) prints text as it arrives. It writes the first image to a new temporary file once the stream ends. Open the printed path and compare the result with the prompt. Remove the image when finished.

## Use Gemini with PostgreSQL

Use the same Gemini API setup with a dedicated local PostgreSQL database. Set `COOKBOOK_DB_URL` to its SQLAlchemy connection URL using the `postgresql+psycopg` driver. Create a fresh database for these examples. The account needs permission to create the `gemini_demo` schema. The recipe example also needs the vector extension.

```bash
python -m pip install sqlalchemy "psycopg[binary]" pgvector pypdf
python cookbook/99_docs/models/gemini_postgres.py
python cookbook/99_docs/models/gemini_pgvector.py
```

The [history example](gemini_postgres.py) can search the web. Check that the second answer refers to Canada and that the script reports two turns. Each run starts a new session. Chat history stays in PostgreSQL.

The [recipe example](gemini_pgvector.py) downloads a public PDF and sends its text to Gemini for embedding. The `thai_recipes` table keeps the index between runs. Compare the shopping list with the PDF and try a different dish. Dispose of the demo database when you no longer need the data.
