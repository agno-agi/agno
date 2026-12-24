# Coordinating search

## Try a design review

The [coordinated search team](01_coordinated_agentic_rag.py) indexes two support design notes in a temporary LanceDB table. The Researcher searches the notes. The leader can pass the results to the Analyst and the Writer. The team chooses which members to call.

Run `./scripts/demo_setup.sh` from the repository root and set `CO_API_KEY` for Cohere and `OPENAI_API_KEY` for OpenAI. Embedding, reranking and model requests can incur charges. The script removes the table on exit.

```bash
uv pip install --python .venvs/demo/bin/python cohere lancedb pyarrow openai
.venvs/demo/bin/python cookbook/03_teams/16_search_coordination/01_coordinated_agentic_rag.py
```

Look for both sources in the final explanation. **Policy lookup** covers the refund rules and **Order lookup** covers the live status tool. Add a named note about the refund deadline and ask the team when to escalate a request.

## Related examples

- [02_coordinated_reasoning_rag.py](02_coordinated_reasoning_rag.py) distributes reasoning across several members.
- [03_distributed_infinity_search.py](03_distributed_infinity_search.py) uses an Infinity reranking service and multiple knowledge sources.
