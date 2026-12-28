# Web search and MCP

Install `openai` and set `OPENAI_API_KEY` in the [demo environment](../README.md).
The model and search services receive your queries. Provider requests can incur charges.

## Use the time server's tools

Install `agno[mcp]` and make sure `uvx` is available. The first run can download `mcp-server-time`.

```bash
.venvs/demo/bin/python cookbook/12_context/02_web_and_mcp/time_server.py
```

[Time server](time_server.py) uses `ContextMode.tools` so the agent can call
the clock directly. Change Tokyo to Rome and check the local time. The
script closes the MCP session even if the status check fails.

## Compare search backends

| Example | Setup | Question |
| --- | --- | --- |
| [Exa SDK](exa_search.py) | `exa-py` and `EXA_API_KEY` | Which CPython release is current? |
| [Exa MCP](exa_mcp.py) | `agno[mcp]`, optional `EXA_API_KEY` | Ask the same question through MCP. |
| [Parallel SDK](parallel_search.py) | `parallel-web` and `PARALLEL_API_KEY` | Compare the CPython release URL. |
| [Parallel MCP](parallel_mcp.py) | `agno[mcp]`, optional `PARALLEL_API_KEY` | Find the latest stable Agno release. |

```bash
.venvs/demo/bin/python cookbook/12_context/02_web_and_mcp/exa_search.py
.venvs/demo/bin/python cookbook/12_context/02_web_and_mcp/exa_mcp.py
.venvs/demo/bin/python cookbook/12_context/02_web_and_mcp/parallel_search.py
.venvs/demo/bin/python cookbook/12_context/02_web_and_mcp/parallel_mcp.py
```

Look for a release number and an official URL. Each agent calls
`query_web`. The public MCP endpoints can work without a search key.
The parent and web agents still use OpenAI.

## Combine sources

[Release research](release_research.py) uses a local upgrade guide, a
read-only SQLite table and Exa MCP. Install `sqlalchemy` and `agno[mcp]`.

```bash
.venvs/demo/bin/python cookbook/12_context/02_web_and_mcp/release_research.py
```

Look for app version 2.1, Python 3.12 and a link to the public documentation.
The guide and database live in a temporary directory.
