# Connect Agent UI to two agents

Start in a fresh terminal on a trusted machine. The demo expects no application login. If discovery returns 401, check whether this terminal inherited `OS_SECURITY_KEY`, `JWT_VERIFICATION_KEY` or `JWT_JWKS_FILE` from another server. Keep the server on loopback, leave `AGENT_OS_HOST` and `AGENT_OS_PORT` unset and stop any other server using port 7777. Set `OPENAI_API_KEY` privately. Model calls can incur charges. Web searches and ticker lookups contact external services. Use only sample data.

Follow the [Agent UI setup](https://docs.agno.com/other/agent-ui) and open the UI at `http://localhost:3000`. In a second terminal, activate the Python environment at the Agno repository root and start [the server](agentos.py).

```bash
uv pip install -U "agno[os]" openai ddgs yfinance
python cookbook/99_docs/agent_ui/agentos.py
```

1. Check [the configuration](http://127.0.0.1:7777/config) for Web Agent and Finance Agent. Set the UI endpoint to `http://127.0.0.1:7777`.
2. Ask Web Agent to find the Python release notes. Ask for the source URL in the same chat.
3. Switch to Finance Agent and ask for the latest available price of MSFT. Try a different symbol and compare the two tables.

Each agent keeps a separate in-memory store and can use up to five earlier runs from the session. Stop with Ctrl+C to discard local history. Provider records may persist.
