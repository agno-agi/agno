# Operations

From the repository root, activate your environment and set `OPENAI_API_KEY`. Requests may incur charges. The examples use fictional tickets and incidents. They have no access to payments or deployments.

## Support and triage

Ask two specialists about a fictional checkout error. A second message on the same ticket clarifies the payment status. Look for the difference between a pending authorization and a settled charge.

Turn a checkout incident into a triage assessment and a proposed plan. A failed assessment stops the workflow before planning. Inspect the two printed steps before acting. Both scripts use temporary SQLite databases that disappear on exit.

```bash
uv pip install -U "agno[sqlite]" openai
python cookbook/99_docs/tutorials/operations/support.py
python cookbook/99_docs/tutorials/operations/incident.py
```

## Company research API

Serve company profiles with a typed response. Only the search and fetch tools from the configured Parallel MCP endpoint are available. Install `uv pip install -U "agno[os,mcp]" uvicorn openai`. Starting the server connects to Parallel. Requests share your query and retrieved content with external providers. Use only public company details. Review the supporting URLs and missing fields before saving a profile. Some providers may restrict access.

Set `OS_SECURITY_KEY` to a fresh random secret in your environment. Start the demo on `127.0.0.1:7777`.

```bash
python cookbook/99_docs/tutorials/operations/company_research.py
```

From a second terminal with the same key, send a request.

```bash
curl --fail-with-body http://127.0.0.1:7777/agents/company-research/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=Research the company at linear.app.' \
  -F 'stream=false'
```

Look for `status` and `content` in the response. Stop with Ctrl+C before starting another service on that port. This shared key is for local demos only.
