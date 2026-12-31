# Ask an agent about three files

The [setup guide](https://docs.agno.com/sdk/setup) uses a workshop itinerary, a list of expenses and a product idea. Both examples can list, search and read the [sample files](data/). They have no tools for editing files or running shell commands.

Run from the repository root in an activated environment. Set `OPENAI_API_KEY`. Questions and file contents can go to OpenAI and incur charges. Keep the sample folder free of private files.

## Propose a folder tree

```bash
uv pip install -e libs/agno openai
python cookbook/99_docs/sdk/setup/sorting_hat.py
```

[Sorting Hat](sorting_hat.py) should place each of the three files in its proposed tree exactly once. Check whether the itinerary and receipts are together. The files stay where they are.

## Ask a follow-up

[Workbench](workbench.py) serves an agent with session history, memory and tracing. It keeps this data in `tmp/workbench.db`.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai
python cookbook/99_docs/sdk/setup/workbench.py
```

In another terminal, check that `workbench` appears in the agent list. Then send both questions in the same session.

```bash
curl -fsS http://127.0.0.1:7777/agents
curl -fsS http://127.0.0.1:7777/agents/workbench/runs \
  -F 'message=When does the return train leave?' \
  -F session_id=workshop -F stream=false
curl -fsS http://127.0.0.1:7777/agents/workbench/runs \
  -F 'message=How much did that train and lunch cost together?' \
  -F session_id=workshop -F stream=false
```

Look for 17:10 in [itinerary.md](data/itinerary.md) and £54 in the second answer. The train cost £42 and lunch cost £12 in [receipts.csv](data/receipts.csv). Stop the server with Ctrl+C. The database remains on disk.
