# A weather tool over stdio

Run from the repository root in a virtual environment with `uv pip install "agno[mcp]" fastmcp openai`. Set `OPENAI_API_KEY` for the client. The calendar and weather data are fictional. Model calls can incur charges.

Run the [client](client.py). It starts the [server](server.py) with the same interpreter, exchanges messages through standard input and output, and closes the subprocess on exit. No separate server command or port is needed.

```bash
python cookbook/91_tools/mcp/local_server/client.py
```

Look for Friday afternoon rain in Lisbon and a temperature of 18 degrees Celsius. Change the city in the question to see how it reaches the tools.
