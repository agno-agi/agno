# Calendar over Streamable HTTP

Run from the repository root in a virtual environment with `uv pip install "agno[mcp]" fastmcp openai`. Set `OPENAI_API_KEY` for the client. The calendar and weather data are fictional. Model calls can incur charges.

Start the [server](server.py) on `http://127.0.0.1:8000/mcp` and leave it running.

```bash
python cookbook/91_tools/mcp/streamable_http_transport/server.py
```

In a second terminal, run the [client](client.py). It uses one connection for both questions.

```bash
python cookbook/91_tools/mcp/streamable_http_transport/client.py
```

Look for Mira’s birthday on Friday and an outdoor workshop at 2 PM in the courtyard. Change the second question to Monday to see an empty calendar. Stop the server with Ctrl+C.

To combine this server with a local weather tool, leave it running and try [multiple_servers.py](../multiple_servers.py).
