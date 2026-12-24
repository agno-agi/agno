# Coordinating search

Compare three ways to give a team access to evidence. Each example creates a fresh LanceDB index from short, fictional notes and removes it on exit. The team leader decides which members to call. Check the member responses to see who searched and which sources they returned.

## Setup

Run `./scripts/demo_setup.sh` from the repository root. Set `CO_API_KEY` for Cohere and `OPENAI_API_KEY` for OpenAI. Embeddings, reranking and model requests can incur charges. All three examples use Cohere embeddings. The first two use Cohere reranking and the third needs a local Infinity server.

```bash
uv pip install --python .venvs/demo/bin/python cohere lancedb pyarrow openai
```

## Research a design

In [01_coordinated_agentic_rag.py](01_coordinated_agentic_rag.py), the Researcher searches two design notes. The Analyst compares them and the Writer cites them in a short explanation.

```bash
.venvs/demo/bin/python cookbook/03_teams/16_search_coordination/01_coordinated_agentic_rag.py
```

Look for both sources. **Policy lookup** covers refund rules and **Order lookup** covers the live status tool. Add a named note about refund deadlines and ask the team when to escalate a request.

## Check a claim against a policy

In [02_coordinated_reasoning_rag.py](02_coordinated_reasoning_rag.py), four members have `ReasoningTools`. Only the Researcher can search the index. The Reviewer checks whether the Analyst's recommendation follows from the evidence. The Writer gives the support team a next step.

```bash
.venvs/demo/bin/python cookbook/03_teams/16_search_coordination/02_coordinated_reasoning_rag.py
```

Claim 104 falls within the 30-day window. The case file leaves the photo requirement unresolved. Add a sentence confirming the photo and see how the recommendation changes. Append `--async` to use asynchronous indexing and streaming.

## Search two indexes with Infinity

In [03_distributed_infinity_search.py](03_distributed_infinity_search.py), the Policy Reader searches standard delivery times. The Depot Reader looks up local delays. Each uses a different table, and Infinity selects the top match from each search. The Reviewer and Writer combine the sources.

Install the client in the demo environment.

```bash
uv pip install --python .venvs/demo/bin/python infinity-client
```

Start the [Infinity server](https://github.com/michaelfeil/infinity) in a separate environment. The first run can download the reranking model.

```bash
uv pip install "infinity-emb[all]"
infinity_emb v2 --model-id BAAI/bge-reranker-base --port 7997
```

In the original terminal, check that the server lists `BAAI/bge-reranker-base` before running the script. If the service fails, the adapter can return the original candidates. Check the server log for successful reranking requests.

```bash
curl --fail http://127.0.0.1:7997/models
.venvs/demo/bin/python cookbook/03_teams/16_search_coordination/03_distributed_infinity_search.py
```

Look for five business days to North Pier during stocktake. Standard delivery takes three days and the local notice adds two. Switch to express delivery and look for three days. Stop the server with Ctrl+C when finished. The example uses synchronous requests because the current async Infinity adapter can skip reranking.
