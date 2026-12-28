# Getting started with Knowledge

Run the first two examples with `qdrant-client` and `openai` installed and
`OPENAI_API_KEY` set. OpenAI handles embeddings and answers. Charges may apply.

```bash
.venvs/demo/bin/python cookbook/11_knowledge/01_getting_started/basic_rag.py
.venvs/demo/bin/python cookbook/11_knowledge/01_getting_started/agentic_rag.py
```

| Example | What to look for |
| --- | --- |
| [Automatic retrieval](basic_rag.py) | The agent gets the coffee guide in its prompt and should answer 12–24 hours for cold brew. |
| [Agentic retrieval](agentic_rag.py) | The agent can search for the serving sizes. The guide lists a 6 oz cappuccino and an 8–12 oz latte. |
| [Loading content](loading_content.py) | Combine a local guide, a PDF URL, a Wikipedia topic, text and a batch of menu prices. The drink and dessert should cost $10 together. |
| [Gemini and Chroma](gemini_knowledge.py) | Search a short introduction using keyword and vector matches. |
| [Website ingestion](website_per_page.py) | Index up to 25 pages and ask for a source URL. The answer depends on the pages discovered. |

Both retrieval examples stop before calling the agent if the guide did not reach the index. Check the file and embedding key if that happens.

The first three scripts use in-memory Qdrant. The local client may warn that
payload indexes have no effect in memory. The loading example also needs
`wikipedia`, `pypdf` and network access for the PDF and Wikipedia.

For website ingestion, start `./cookbook/scripts/run_qdrant.sh` and install
`sqlalchemy` and `beautifulsoup4`. The `website-pages` collection and
`tmp/agno_docs_contents.db` persist so subsequent runs can refresh pages.
Use a development server. Configured third-party page extractors may incur charges.

## Try Gemini and Chroma

Install `google-genai` and `chromadb` and set `GOOGLE_API_KEY`. Gemini embeds
the introduction and answers the question. Google API charges can apply.
Chroma runs in memory and needs no database server.

```bash
.venvs/demo/bin/python cookbook/11_knowledge/01_getting_started/gemini_knowledge.py
```

Look for an explanation of what you can build with Agno and how AgentOS
serves it. Try changing the introduction and running the script again.
