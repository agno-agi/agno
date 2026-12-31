# Tools

Start with [a weather function and a toolkit](building_tools/direct_invocation.py). Install `agno` in your environment and run this command from the repository root.

```bash
python cookbook/91_tools/building_tools/direct_invocation.py
```

Both the synchronous and asynchronous calls return a sunny forecast for London and a temperature of 18°C. The example uses fixed data and needs no API key.

To let an agent choose when to call a function, try [reading Hacker News](building_tools/python_function_as_tool.py). For a local server example, see [read a file with MCP](mcp/filesystem.py).

## Report progress from a tool

Run [tool_progress.py](building_tools/tool_progress.py) to follow three simulated image resizes from the first update through completion. [MCP tasks](mcp/tasks/) use the same events for background reports.

## Find an example

Each guide lists its own dependencies, credentials and optional flags. Use a test account with limited permissions. Check what the script sends to the model or provider before running it. Live requests can incur charges.

| Guide | What to try | First script |
| --- | --- | --- |
| [Advisors](advisor_tools/) | Ask another model to critique a draft or escalate a difficult question. | [basic.py](advisor_tools/basic.py) |
| [Antigravity](antigravity/) | Work with files from a remote task. | [antigravity_tools.py](antigravity/antigravity_tools.py) |
| [Build a tool](building_tools/) | Call a function directly, pass agent settings to it or stream progress. | [direct_invocation.py](building_tools/direct_invocation.py) |
| [Business services](business/) | Look up a brand, customer, product or support ticket. | [brandfetch_tools.py](business/brandfetch_tools.py) |
| [Code hosting](code_hosting/) | Read pull requests and issues or preview a GitHub star. | [composio_tools.py](code_hosting/composio_tools.py) |
| [Coding tools](coding_tools/) | Give an agent tools to work with code in a project. | [all_tools.py](coding_tools/all_tools.py) |
| [Data analysis](data_analysis/) | Compare DuckDB, Pandas and SQL or chart a small dataset. | [visualization_tools.py](data_analysis/visualization_tools.py) |
| [Databases](databases/) | Inspect schema metadata in PostgreSQL, Redshift, BigQuery or Neo4j. | [postgres_tools.py](databases/postgres_tools.py) |
| [Docling](docling_tools/) | Convert documents into text for an agent. | [paths.py](docling_tools/paths.py) |
| [Retries and errors](exceptions/) | Ask for another ingredient or stop a shopping run. | [retry_tool_call.py](exceptions/retry_tool_call.py) |
| [Code and browser execution](execution/) | Inspect the permissions for a command, sandbox or browser session. | [python_tools.py](execution/python_tools.py) |
| [Files](files/) | Read, search and create local files. | [local_file_system_tools.py](files/local_file_system_tools.py) |
| [Finance](finance/) | Compare fictional closing prices before connecting a market data provider. | [custom_provider.py](finance/custom_provider.py) |
| [Google Workspace](google/) | Read mail, check calendars and work with Drive, Sheets and Slides. | [basic.py](google/gmail/basic.py) |
| [Knowledge and memory](knowledge/) | Compare retrieval with a catalog lookup or save a preference. | [knowledge_management_tools.py](knowledge/knowledge_management_tools.py) |
| [Model Context Protocol](mcp/) | Connect an agent to a server and choose which tools it can call. | [client.py](mcp/local_server/client.py) |
| [Images and video](media/) | Caption a local clip or generate an image or video. | [moviepy_video_tools.py](media/moviepy_video_tools.py) |
| [Messaging](messaging/) | Preview outgoing messages or inspect delivery status. | [resend_tools.py](messaging/resend_tools.py) |
| [Model tools](models/) | Use a model as a tool for editing, transcription or generation. | [azure_openai_tools.py](models/azure_openai_tools.py) |
| [Parallel](parallel/) | Preview a structured task or run a search with Parallel. | [output_schemas.py](parallel/output_schemas.py) |
| [Tasks and scheduling](productivity/) | Find an issue, list meetings or inspect a paused schedule. | [scheduler_tools.py](productivity/scheduler_tools.py) |
| [Public data](public_data/) | Find a route, weather report, news story or catalog entry. | [hackernews_tools.py](public_data/hackernews_tools.py) |
| [Search](search/) | Compare search providers, result filters and citations. | [duckduckgo_tools.py](search/duckduckgo_tools.py) |
| [Speech](speech/) | Preview a voice request, generate a recording or transcribe audio. | [gandr_tools.py](speech/gandr_tools.py) |
| [Tool configuration](tool_configuration/) | Change available tools, cache calls or stop after a result. | [add_tool_after_initialization.py](tool_configuration/add_tool_after_initialization.py) |
| [Tool decorator](tool_decorator/) | Use @tool to define how a function runs. | [tool_decorator.py](tool_decorator/tool_decorator.py) |
| [Tool hooks](tool_hooks/) | Inspect calls and handle results before returning them to the agent. | [tool_hook.py](tool_hooks/tool_hook.py) |
| [Web readers](web_readers/) | Follow a redirect, extract an article or read a website. | [web_tools.py](web_readers/web_tools.py) |
| [Workspace tools](workspace_tools/) | Limit the files an agent can access. | [basic_usage.py](workspace_tools/basic_usage.py) |

See also the [documentation examples](../99_docs/tools/).
