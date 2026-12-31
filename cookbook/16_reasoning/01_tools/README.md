# Reasoning tools

Start with the [river crossing](../00_quickstart/) for a simple planning
example. Then try checking a booking against a source. From the repository
root, use the [demo environment](../README.md) with `openai` and `qdrant-client`
installed. Set `OPENAI_API_KEY`. The example sends a sample note to OpenAI
for embedding and makes paid model calls.

```bash
python cookbook/16_reasoning/01_tools/knowledge_tools.py
```

Oak has room for 24 people but needs a whiteboard. Change the group to 15
and check whether the agent picks Cedar. The database lives in memory.

In the two capture examples, compare the length of the reasoning text in
both delivery modes. A completed tool call can return no reasoning content.
Search and finance examples send queries to external services.

## Combine planning, knowledge and memory

[Recommend a workshop](combine_toolkits.py) with one saved preference, one schedule and four tools. Only ReasoningTools provides think and analyze. The other two toolkits expose read operations. SQLite and Qdrant run in memory. OpenAI receives sample data and handles both embeddings and model calls, which can incur charges.

```bash
uv pip install agno openai sqlalchemy qdrant-client
python cookbook/16_reasoning/01_tools/combine_toolkits.py
```

Look for the afternoon weaving class. Change the saved preference to morning demonstrations and run again.

## Compare tools with a separate model

[Check the historical argument](check_history.py) for claims that need evidence. The agent has no source retrieval. In [the Fibonacci example](check_fibonacci.py), GPT-4.1 can call explicit planning tools. Verify that the sequence for seven terms ends in 8.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/01_tools/check_history.py
.venvs/demo/bin/python cookbook/16_reasoning/01_tools/check_fibonacci.py
```

The [capture example](capture_with_tools.py) asks for the same sum twice, once normally and once with streamed events. Expect 55. By default it uses reasoning tools. Add `--separate-stage` to have GPT-6.1 Terra work first and GPT-4.1 write the answer. This requires access to both models and makes two requests per run. Check warnings for a failed first pass. The counts describe available text, which may include the first answer.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/01_tools/capture_with_tools.py --separate-stage
```

## Other requirements

| Example or provider | Packages and access |
| --- | --- |
| OpenAI | `openai` and `OPENAI_API_KEY`. Web search also requires `ddgs`. |
| Knowledge | OpenAI plus `qdrant-client`. OpenAI embeds the sample booking note. Qdrant runs in memory. |
| Memory and workflow | OpenAI plus `sqlalchemy` and `ddgs`. Each run has a fresh in-memory SQLite database. The workflow can also read Hacker News. |
| Azure OpenAI | `openai`, `ddgs`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT` and an `AZURE_OPENAI_DEPLOYMENT` for GPT-5.6 Luna. |
| Cerebras | `cerebras-cloud-sdk` and `CEREBRAS_API_KEY`. |
| Claude | `anthropic`, `ddgs` and `ANTHROPIC_API_KEY`. |
| Gemini | `google-genai`, `yfinance` and `GOOGLE_API_KEY`. |
| Groq | `groq`, `ddgs` and `GROQ_API_KEY`. |
| IBM watsonx.ai | `ibm-watsonx-ai`, `IBM_WATSONX_API_KEY`, `IBM_WATSONX_PROJECT_ID` and `IBM_WATSONX_URL` for your region. |
| Llama | `llama-api-client`, `yfinance` and `LLAMA_API_KEY`. |
| Ollama | `ollama`, `ddgs` and a [local server](../02_models/ollama/) with `llama3.2:latest`. For `--news`, use Hacker News instead of web search. Both contact external services. |

The former Vercel v0 example is in the [historical collection](../../90_models/vercel/).

## Change the model or source

Use [Groq](groq_finance_agent.py) with GPT-OSS for the same comparison as Qwen. Or have [local Llama](ollama_reasoning_tools.py) request five stories from Hacker News. Check the returned links.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/01_tools/groq_finance_agent.py --model openai/gpt-oss-120b
.venvs/demo/bin/python cookbook/16_reasoning/01_tools/ollama_reasoning_tools.py --news
```

## Examples

- [azure_openai_reasoning_tools.py](azure_openai_reasoning_tools.py) — Use reasoning tools with Azure OpenAI to check market data.
- [capture_with_knowledge.py](capture_with_knowledge.py) — Check reasoning content after a search in two delivery modes.
- [capture_with_tools.py](capture_with_tools.py) — Measure reasoning content in a run and the final stream event.
- [cerebras_reasoning_tools.py](cerebras_reasoning_tools.py) — Use reasoning tools with GPT-OSS on Cerebras to solve a river crossing.
- [claude_reasoning_tools.py](claude_reasoning_tools.py) — Use reasoning tools with Claude to check market data.
- [gemini_finance_agent.py](gemini_finance_agent.py) — Use reasoning tools with Gemini Flash to check market data.
- [gemini_reasoning_tools.py](gemini_reasoning_tools.py) — Use reasoning tools with Gemini Pro to check market data.
- [groq_finance_agent.py](groq_finance_agent.py) — Use reasoning tools with Qwen or GPT-OSS on Groq to check market data.
- [ibm_watsonx_reasoning_tools.py](ibm_watsonx_reasoning_tools.py) — Use reasoning tools with Llama on watsonx.ai to solve a river crossing.
- [knowledge_tools.py](knowledge_tools.py) — Check a workshop booking against a short note in memory.
- [llama_reasoning_tools.py](llama_reasoning_tools.py) — Use reasoning tools with Llama to check market data.
- [memory_tools.py](memory_tools.py) — Recall a travel preference in a second session with memory tools.
- [ollama_reasoning_tools.py](ollama_reasoning_tools.py) — Use Ollama to check market data or compare Hacker News stories.
- [openai_reasoning_tools.py](openai_reasoning_tools.py) — Use reasoning tools with OpenAI to check market data.
- [workflow_tools.py](workflow_tools.py) — Run a research and writing workflow as an agent tool.
