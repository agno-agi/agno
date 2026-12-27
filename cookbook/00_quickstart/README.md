# Build a stock research desk

A chipmaker's inventory is growing faster than its revenue. What would you ask on the next earnings call? Start with a single agent, then give it tools, a quarterly update and a way to remember what matters to you.

## Ask your first question

Use Python 3.12. Set `OPENAI_API_KEY` in your shell. Run the commands from the repository root. Model and embedding requests incur charges.

```bash
uv pip install 'agno[openai]>=3.3.6,<4'
python cookbook/00_quickstart/agent.py
```

Open [agent.py](agent.py). Look for a one-sentence summary and one question. Change inventory growth from 30% to 3% and see how the question changes.

## Give the agent more to work with

Install the dependencies for the remaining examples once.

```bash
uv pip install -r cookbook/00_quickstart/requirements.txt
```

Run each script independently with `python cookbook/00_quickstart/<filename>`.

| Lesson | What to try |
| --- | --- |
| 2. [Call a tool](agent_with_tools.py) | Ask for a stock price, then a sector. Which Yahoo Finance tool runs each time? |
| 3. [Search a quarterly update](agent_with_knowledge.py) | Check the answer against the [fictional report](data/quarterly_update.md). What could happen to advance orders? |
| 4. [Remember a preference](agent_with_memory.py) | A second session recalls the same reader's sector and preferred format. Change the reader ID on the second call. |
| 5. [Learn a research method](agent_with_learning.py) | One analyst teaches a rule about inventory. An editor with a different user ID asks for it. |
| 6. [Compare two analysts](team.py) | Read the bull and bear cases for NVDA. Look for both analysts and a question they leave open. |
| 7. [Write a brief in order](workflow.py) | Follow the same company through research, analysis and editing. Compare the fixed sequence with the team. |

Use sample data. Yahoo Finance receives ticker symbols and can return delayed or missing data. OpenAI receives prompts and source text. SQLite and Chroma persist data under `tmp/quickstart/openai/` relative to the working directory. Use the same directory across runs. Lessons saved by the learning agent are shared across users.

## 8. Serve the research desk

Run the knowledge lesson once to index the report. Then run [agent_os.py](agent_os.py).

```bash
python cookbook/00_quickstart/agent_with_knowledge.py
python cookbook/00_quickstart/agent_os.py
```

In a second terminal, check for five agents, one team and one workflow. The last command makes a model request.

```bash
curl -fsS http://127.0.0.1:7777/health
curl -fsS http://127.0.0.1:7777/config
curl -fsS http://127.0.0.1:7777/agents/research-analyst/runs \
  -F 'message=Revenue rose 12% and inventory rose 30%.' -F 'stream=false'
```

Tracing is enabled. Keep this server local and stop it with Ctrl+C.

## Keep exploring

- [Validate a quote](../02_agents/01_input_output/structured_quote.py) or [type both the request and response](../02_agents/01_input_output/typed_research_request.py).
- [Resume a conversation](../02_agents/04_state_and_session/research_session.py) or [maintain a watchlist](../02_agents/04_state_and_session/watchlist.py).
- [Check incoming requests](../02_agents/07_guardrails/research_guardrails.py) or [approve a draft](../02_agents/09_human_in_the_loop/approve_research_brief.py).
- [Browse complete applications](../01_examples/) or review the [test log](TEST_LOG.md).
