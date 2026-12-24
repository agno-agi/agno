# Build a market research agent

Start with a question about a stock price. Add a typed response, save a conversation, and let two analysts compare their findings. The last example serves all twelve lessons in AgentOS.

## Run the first example

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). Set `OPENAI_API_KEY` in your shell. Each script can make paid model requests. Market lookups also send ticker symbols to Yahoo Finance. Use sample data in the learning and memory examples.

From the repository root, run

```bash
uv venv .venvs/quickstart --python 3.12
source .venvs/quickstart/bin/activate
uv pip install -r cookbook/00_quickstart/requirements.txt
python cookbook/00_quickstart/agent_with_tools.py
```

Look for `get_current_stock_price` and a quote for AAPL. The number can change. Try asking about a company's sector and compare which tool runs.

## Choose a lesson

Each lesson runs independently. Use the same command with a different filename. The examples teach how to build agents. Market data can be delayed or unavailable.

### Call a tool and validate the result

| Example | What to try |
| --- | --- |
| [Look up a stock price](agent_with_tools.py) | Try asking about a sector. Compare the tool name with the first run. |
| [Use a typed quote](agent_with_structured_output.py) | Compare the validated NVDA price with the cost of ten shares calculated in Python. |
| [Validate both sides of a request](agent_with_typed_input_output.py) | Compare a quick AAPL request with a deep NVDA report. Try an invalid ticker. |

### Choose what persists

| Example | What to try |
| --- | --- |
| [Continue a conversation after a restart](agent_with_storage.py) | Run the same script twice. The follow-up remembers both companies. |
| [Carry preferences across sessions](agent_with_memory.py) | Start a second session with the same user ID to recall a saved formatting preference. |
| [Manage a watchlist with tools](agent_with_state_management.py) | Add two tickers, remove one and inspect the restored list on a second run. |
| [Answer from a local document](agent_search_over_knowledge.py) | Search the bundled Agno overview for guidance on choosing a workflow. |
| [Share a research method across users](agent_with_learning.py) | Check whether a second user can retrieve the first user’s research rule. |

### Check inputs and review actions

| Example | What to try |
| --- | --- |
| [Check requests before using a model](agent_with_guardrails.py) | Compare a normal question with three messages that stop before the model call. |
| [Review a brief before publication](human_in_the_loop.py) | Review the proposed brief. Type `y` to approve the simulation or press Enter to decline. Nothing is published. |

### Coordinate several agents

| Example | What to try |
| --- | --- |
| [Compare two analysts’ findings](multi_agent_team.py) | See what the bull and bear analysts contribute to the leader’s response. |
| [Write a report in three steps](sequential_workflow.py) | Follow the data, analysis and writing steps in order. |

## Where the data goes

SQLite saves the conversation, user preferences and watchlist in separate databases under `tmp/quickstart/openai/`. Chroma saves document embeddings and shared lessons in separate collections there. The knowledge and learning scripts use `text-embedding-3-small` with the same API key. They send the source text and search queries to OpenAI.

The storage example turns off provider response chaining so you can inspect what persists locally. It still sends prior messages with the next model request. A new session starts a new conversation. A new user ID selects a different personal memory. Shared lessons remain available across users.

For a clean run, stop any running examples and use a fresh working directory with the same virtual environment and absolute script paths. Older quickstart data stays separate.

## Serve all the examples

Run the knowledge lesson once to index the [bundled overview](data/agno_overview.md), then start the local server from the same directory.

```bash
python cookbook/00_quickstart/agent_search_over_knowledge.py
python cookbook/00_quickstart/run.py
```

In a second terminal, check the server and send a question. The final command makes a model request.

```bash
curl -fsS http://127.0.0.1:7777/health
curl -fsS http://127.0.0.1:7777/config
curl -fsS http://127.0.0.1:7777/agents/agent-with-tools/runs \
  -F 'message=What is the latest price for AAPL?' -F 'stream=false'
```

The server registers ten agents, one team and one workflow. Connect [AgentOS](https://os.agno.com) to `http://127.0.0.1:7777` to try the [sample prompts](config.yaml). Tracing is enabled. Use test data and keep this server on your machine. Stop it with Ctrl+C.

## Next steps

- Explore [Agents](../02_agents), [Teams](../03_teams), [Workflows](../04_workflows) and [AgentOS](../05_agent_os).
- Compare [Knowledge](../11_knowledge), [Memory](../14_memory) and [Learning](../15_learning).
- Switch [model providers](../90_models). If you also change the embedder, use fresh collections.
- See the [verification plan](TEST_PROMPT.md) and [test results](TEST_LOG.md).
