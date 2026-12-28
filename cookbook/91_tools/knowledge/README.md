# Knowledge and memory

Compare retrieval with a catalog lookup or save a preference. Run the examples from the repository root.

## Compare a knowledge catalog with a search

Install `agno openai qdrant-client` and set `OPENAI_API_KEY`. Both scripts create a fresh in-memory Qdrant collection and close it on exit. OpenAI processes sample text for embeddings and model responses. Charges may apply.

- [Inspect a catalog](knowledge_management_tools.py). Python loads a returns policy. The operator can only list content records. Check the policy name and status.
- [Search shared knowledge](knowledge_tool.py). An agent and a team each add one approved fact in Python. The receptionist can only search. Look for both the 2 PM check-in and 6 PM pickup times.

```bash
python cookbook/91_tools/knowledge/knowledge_management_tools.py
python cookbook/91_tools/knowledge/knowledge_tool.py
```

## Connect a test account

Review permissions before connecting to a service. Examples using OpenAI need `OPENAI_API_KEY` and send tool results to the model. Model calls can incur charges.

### [Zep](zep_tools.py)

Recall a workshop preference from the same thread in two runs. Use `ZEP_API_KEY` for a test project and replace `demo-user demo-thread` with a dedicated pair of IDs. Connecting can create the user and thread, even without `--save`. Each `--save` appends one persistent sample preference. Repeat without `--save` and add `--use-async` to compare recall. The model receives the thread messages as context and has no Zep tools. This example uses the 3.30.0 thread API. The 4.x client uses different identifiers.

```bash
uv pip install agno openai zep-cloud==3.30.0
python cookbook/91_tools/knowledge/zep_tools.py demo-user demo-thread --save
```

## Preview a tool before using a service

Run the script from the repository root in an activated environment. Without
a flag it prints help. The flagged commands use `OPENAI_API_KEY` and can incur
charges. See also the [temporary Morph edit](../models/README.md#review-a-morph-edit).

### Save one preference in Mem0

Install `agno openai mem0ai` and set `MEM0_API_KEY` for a dedicated project.
Leave `MEM0_ORG_ID` and `MEM0_PROJECT_ID` unset. [Save the sample](mem0_tools.py)
to a fresh user ID. The script prints the ID and the service response.
A pending write may take time to appear and the record remains in the project.

```bash
python cookbook/91_tools/knowledge/mem0_tools.py --save
```

Only `add_memory` is exposed. With `mem0ai` 2.0.7, the toolkit's search and list
methods still pass a top-level `user_id` that the Platform SDK rejects. For
those reads use an explicit user filter in the SDK. The toolkit's delete-all
operation affects every memory for the user.

## Search, read and index public sources

Run one example from the repository root. Install `agno openai` and the
packages in its row. Set `OPENAI_API_KEY` and any variables listed below.
Each example makes live requests. Model calls, embeddings and provider
operations can incur charges. Only use content you can share with the providers.

| Example | Additional packages | Additional variables | What to compare |
| --- | --- | --- | --- |
| [Summarize an Agno guide](website_tools.py) | `beautifulsoup4 httpx` | None | Use a fixed starting URL so the agent can call the tool without passing a web address. The reader can follow links and return several documents. |
| [Search a website and a local PDF](website_tools_knowledge.py) | `beautifulsoup4 httpx qdrant-client pypdf` | None | Index the guide in memory with Qdrant. Add `--pdf path/to/file.pdf` to include a local text PDF. Use only content you can share with OpenAI for embeddings and answers. |
| [Follow an llms.txt index](llms_txt_tools.py) | `beautifulsoup4 httpx` | None | Read an index and one page on `docs.agno.com`. Compare the printed URLs with the source cited in the answer. |
| [Index pages from llms.txt](llms_txt_tools_knowledge.py) | `beautifulsoup4 httpx qdrant-client` | None | Load up to three pages from the index, skipping optional entries. Check the chunk count and the agent’s search query. The in-memory Qdrant collection lasts one run and uses OpenAI embeddings. |

The indexed examples use a fresh in-memory collection. Nothing needs to be
started or deleted in a separate database. Inspect the source URLs before
relying on a summary.
