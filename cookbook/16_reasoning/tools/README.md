# Reasoning tools

For the river crossing, install `openai` and set `OPENAI_API_KEY`. Provider calls can incur charges. Search and finance examples send queries to external services.

From the repository root, use the [demo environment](../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/tools/reasoning_tools.py
```

The farmer must take the chicken across first. Ask what happens if the grain goes first. In the two capture examples, look for the length of the returned reasoning text in both delivery modes. A tool call can complete with no reasoning content.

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
| Ollama | `ollama`, `ddgs` and a [local server](../models/ollama/) with `llama3.2:latest`. Web search still leaves your machine. |
| Vercel | `openai`, `ddgs` and `V0_API_KEY`. |

## Examples

- [azure_openai_reasoning_tools.py](azure_openai_reasoning_tools.py) — Use reasoning tools with Azure OpenAI to check market data.
- [capture_reasoning_content_knowledge_tools.py](capture_reasoning_content_knowledge_tools.py) — Check reasoning content after a search in two delivery modes.
- [capture_reasoning_content_reasoning_tools.py](capture_reasoning_content_reasoning_tools.py) — Measure reasoning content in a run and the final stream event.
- [cerebras_reasoning_tools.py](cerebras_reasoning_tools.py) — Use reasoning tools with GPT-OSS on Cerebras to solve a river crossing.
- [claude_reasoning_tools.py](claude_reasoning_tools.py) — Use reasoning tools with Claude to check market data.
- [gemini_finance_agent.py](gemini_finance_agent.py) — Use reasoning tools with Gemini Flash to check market data.
- [gemini_reasoning_tools.py](gemini_reasoning_tools.py) — Use reasoning tools with Gemini Pro to check market data.
- [groq_finance_agent.py](groq_finance_agent.py) — Use reasoning tools with Qwen on Groq to check market data.
- [ibm_watsonx_reasoning_tools.py](ibm_watsonx_reasoning_tools.py) — Use reasoning tools with Llama on watsonx.ai to solve a river crossing.
- [knowledge_tools.py](knowledge_tools.py) — Check a workshop booking against a short note in memory.
- [llama_reasoning_tools.py](llama_reasoning_tools.py) — Use reasoning tools with Llama to check market data.
- [memory_tools.py](memory_tools.py) — Recall a travel preference in a second session with memory tools.
- [ollama_reasoning_tools.py](ollama_reasoning_tools.py) — Use reasoning tools with Ollama to check market data.
- [openai_reasoning_tools.py](openai_reasoning_tools.py) — Use reasoning tools with OpenAI to check market data.
- [reasoning_tools.py](reasoning_tools.py) — Use reasoning tools with OpenAI to solve a river crossing.
- [vercel_reasoning_tools.py](vercel_reasoning_tools.py) — Use reasoning tools with Vercel v0 to check market data.
- [workflow_tools.py](workflow_tools.py) — Run a research and writing workflow as an agent tool.
