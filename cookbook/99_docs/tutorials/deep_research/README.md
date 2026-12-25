# Deep research

Run from the repository root in an activated environment. Keep the scripts together so the team, decision and API examples can import [review.py](review.py).

## Start offline

Run the fictional Alder supplier review locally. Two independent checks calculate gross margin and on-time delivery. The risk step combines both results with the market context.

```bash
uv pip install -U agno
python cookbook/99_docs/tutorials/deep_research/review.py
```

Look for a 30% margin and 84% on-time delivery. A quarterly average can hide seasonal delays. The memo asks for monthly data.

## Compare specialists

Let a Gemini lead select reviewers or use `--broadcast` to request both perspectives. Compare the member responses with the synthesis. Set `GOOGLE_API_KEY` with access to `gemini-3.1-pro-preview`. Gemini requests may incur charges.

```bash
uv pip install -U google-genai
python cookbook/99_docs/tutorials/deep_research/orchestration.py
python cookbook/99_docs/tutorials/deep_research/orchestration.py --broadcast
```

## Add evidence and propose a decision

Set `OPENAI_API_KEY`. Model and embedding requests can incur charges. Use only the fictional data here.

- **Grounding**. Combine a standing 90% threshold, a searchable delivery report and one read-only tool for the previous quarter’s memo. Keep [prior_memo.md](prior_memo.md) beside the script. Check whether 39 of 50 improved to 42 of 50.
- **Learning**. Pass a reusable comparison method between two agents with separate histories and one shared learning store. Chroma is in memory. The global namespace is shared across these two agents only for this process. Keep personal data out of it.
- **Decision**. Turn the review into a typed proposal. A pilot extension needs a positive budget up to $5,000. The other recommendations require zero. No money is committed. Check the cited sections before relying on the proposal.

```bash
uv pip install -U openai chromadb
python cookbook/99_docs/tutorials/deep_research/grounding.py
python cookbook/99_docs/tutorials/deep_research/learning.py
python cookbook/99_docs/tutorials/deep_research/decision.py
```

## Serve the local review

Expose the local review over HTTP. Each request supplies a question about the same fixed evidence. Install `uv pip install -U "agno[os]" uvicorn`. The server runs only the deterministic steps and keeps demo state in memory.

Set `OS_SECURITY_KEY` to a fresh random secret in your environment. Start the demo on `127.0.0.1:7777`.

```bash
python cookbook/99_docs/tutorials/deep_research/serve_review.py
```

From a second terminal with the same key, send a request.

```bash
curl --fail-with-body http://127.0.0.1:7777/workflows/alder-review/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=What risks should we investigate?' \
  -F 'stream=false'
```

Look for `status` and `content` in the response. Stop with Ctrl+C before starting another service on that port. This shared key is for local demos only.
