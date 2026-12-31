# Build agents with OpenAI

These examples use OpenAI Responses. Set `OPENAI_API_KEY` and run one example at a time from the repository root. Model calls, searches and uploads can incur charges. Use files you have permission to share.

```bash
uv pip install agno openai
python cookbook/90_models/openai/agents/structured_output.py
```

## Request a typed movie pitch

Look for the title, setting, character names and storyline. Compare the default strict schema with `--mode guided` and `--mode json`. Each run requests one pitch.

## Search with a tool

The agent can send the query to a search service. Look for Friday visiting hours and a link to the Louvre. Change the question to try another museum.

```bash
uv pip install ddgs
python cookbook/90_models/openai/agents/tool_use.py
```

## Inspect web search citations

Check the title and URL of each citation below the response. When no links are returned the example says so. Search requests can incur additional charges.

```shell
python cookbook/90_models/openai/agents/citations.py
```

## Inspect memory and stored history

Install `sqlalchemy` for SQLite. Set `OPENAI_API_KEY` and run these examples
from the repository root. Provider requests can incur charges.

- [memory.py](memory.py) — Compare the rider’s long-term preferences with today’s trip details. Both stay in memory until exit. Summaries and memories can involve additional model calls.
- [memory_events.py](memory_events.py) — The agent streams its answer and prints the memories and summary as their events arrive. Both are held in memory until exit. These updates can incur extra model charges.
- [db.py](db.py) — The script closes its first SQLite connection, reopens the same temporary database and restores the meeting details. Look for two messages before the follow-up. The database is removed on exit.

```bash
python cookbook/90_models/openai/agents/db.py
```

## Choose how to send a request

- [verbosity_control.py](verbosity_control.py) — Add `--verbosity low` or `--verbosity medium` to change the amount of detail requested for the release note. Each run makes one request.
- [reasoning_with_constraints.py](reasoning_with_constraints.py) — Look for the single start time of `10:00`. Try changing Lee’s departure time and compare the answer.

```bash
python cookbook/90_models/openai/agents/verbosity_control.py --verbosity low
```

## Ask a question about a PDF

Set `PGVECTOR_DB_URL` to the SQLAlchemy URL for a development PostgreSQL database with pgvector. Use the `postgresql+psycopg://` driver. The script stores text and embeddings in a table named `ai.cookbook_pdf_<hash>`. Run it again with a different question to reuse the same index.

These examples send data to OpenAI and can incur charges. Use only files you can share. The PDF example sends extracted text for embedding, then sends the question and retrieved passages to OpenAI Responses.

```shell
uv pip install -U "psycopg[binary]" pgvector pypdf sqlalchemy
python cookbook/90_models/openai/agents/knowledge.py program.pdf "Where does the workshop take place?"
```

## Retrieve an image from the last run

OpenAI Responses calls the image tool once. The script retrieves the image from the in-memory session, saves it in the system temporary directory and prints the path.

```shell
python cookbook/90_models/openai/agents/generate_images.py
```

## Compare attachments

Set `OPENAI_API_KEY`. Model calls can incur charges. Pass only files you have
permission to share with OpenAI. Local examples send their contents in the
request. Use an existing PDF file ID in place of `file-REPLACE_ME`.

| Run from the repository root | What to look for |
| --- | --- |
| `python cookbook/90_models/openai/agents/image_agent.py` | Look for the name of the bridge and two visual clues. Change the URL to try another public landmark. |
| `python cookbook/90_models/openai/agents/image_agent_bytes.py photo.jpg` | Try a different JPEG and compare the descriptions. The filename stays local. |
| `python cookbook/90_models/openai/agents/image_agent_with_memory.py` | The second request refers to the original caption. Both turns share one in-memory session. |
| `python cookbook/90_models/openai/agents/pdf_input_bytes.py report.pdf` | Look for two points supported by the document. This sends the filename and PDF contents in the request. |
| `python cookbook/90_models/openai/agents/pdf_input_local.py report.pdf` | Compare the suggested starting point with the first page of the document. Agno sends the file contents inline. |
| `python cookbook/90_models/openai/agents/pdf_input_file_upload.py file-REPLACE_ME` | Pass the ID of an existing PDF available to your project. The script references that file without uploading it again or deleting it. |
| `python cookbook/90_models/openai/agents/pdf_input_url.py` | OpenAI retrieves the PDF from the URL. Change the ingredient and see which recipe the agent suggests. |

For a comparison of automatic and explicit MIME types, run
`python cookbook/90_models/openai/agents/image_agent_file.py photo.jpg`.
That example sends the JPEG twice.
