# Getting started with Knowledge

Run the first two examples with `qdrant-client` and `openai` installed and
`OPENAI_API_KEY` set. OpenAI handles embeddings and answers. Charges may apply.

```bash
.venvs/demo/bin/python cookbook/07_knowledge/01_getting_started/01_basic_rag.py
.venvs/demo/bin/python cookbook/07_knowledge/01_getting_started/02_agentic_rag.py
```

| Example | What to look for |
| --- | --- |
| [Automatic retrieval](01_basic_rag.py) | The agent gets the coffee guide in its prompt and should answer 12–24 hours for cold brew. |
| [Agentic retrieval](02_agentic_rag.py) | The agent can search for the serving sizes. The guide lists a 6 oz cappuccino and an 8–12 oz latte. |
| [Loading content](03_loading_content.py) | Combine a local guide, a PDF URL, a Wikipedia topic, text and a batch of menu prices. The drink and dessert should cost $10 together. |
| [Website ingestion](05_website_per_page.py) | Index up to 25 pages and ask for a source URL. The answer depends on the pages discovered. |

The first three scripts use in-memory Qdrant. The local client may warn that
payload indexes have no effect in memory. The loading example also needs
`wikipedia`, `pypdf` and network access for the PDF and Wikipedia.

For website ingestion, start `./cookbook/scripts/run_qdrant.sh` and install
`sqlalchemy` and `beautifulsoup4`. The `website-pages` collection and
`tmp/agno_docs_contents.db` persist so subsequent runs can refresh pages.
Use a development server. Configured third-party page extractors may incur charges.
