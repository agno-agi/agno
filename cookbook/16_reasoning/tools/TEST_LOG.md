# Tools test log

## 2026-12-24 · SDK request checks

**PASS** in both development and demo environments with temporary state. Each import ran with credentials unset. HTTP fixtures intercepted SDK requests. No live model, search, pricing or account access was tested.

From the repository root, run `.venvs/demo/bin/python cookbook/16_reasoning/tools/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [check_history.py](check_history.py) | The Responses request included think and analyze. A simulated think call fed the result back to GPT-6.1 Terra. |
| [check_fibonacci.py](check_fibonacci.py) | GPT-4.1 received the explicit tool result. A simulated HTTP 400 returned no answer. |
| [azure_openai_reasoning_tools.py](azure_openai_reasoning_tools.py) | The configured Azure deployment received reasoning and search tools through Chat Completions. |
| [capture_reasoning_content_reasoning_tools.py](capture_reasoning_content_reasoning_tools.py) | Both modes printed the answer and nonzero character counts. Checked `--separate-stage`, direct tool results, HTTP errors, cancellation and an incomplete stream. |
| [cerebras_reasoning_tools.py](cerebras_reasoning_tools.py) | The Cerebras SDK streamed a think request and passed the result to GPT-OSS. |
| [claude_reasoning_tools.py](claude_reasoning_tools.py) | Claude Sonnet 4.6 received web search and reasoning tools. A streamed think request completed. |
| [gemini_reasoning_tools.py](gemini_reasoning_tools.py) | Gemini 2.5 Pro received finance and reasoning functions. A streamed think request completed. |
| [groq_finance_agent.py](groq_finance_agent.py) | Both Qwen and GPT-OSS sent a think request and received its result. The tools included web search. |
| [ollama_reasoning_tools.py](ollama_reasoning_tools.py) | The default offered web search. With `--news`, Llama requested five simulated stories. Both calls used localhost without an authorization header. |
| [openai_reasoning_tools.py](openai_reasoning_tools.py) | The Responses request registered web search, think and analyze. Verified a think result reached the next model request. |
| [reasoning_tools.py](reasoning_tools.py) | The Responses request included think and analyze and the model received a think result. |

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/tools/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [azure_openai_reasoning_tools.py](azure_openai_reasoning_tools.py) | Observed streamed fixture output. |
| [capture_reasoning_content_knowledge_tools.py](capture_reasoning_content_knowledge_tools.py) | Both modes retrieved the note. A search alone returned zero reasoning characters. |
| [capture_reasoning_content_reasoning_tools.py](capture_reasoning_content_reasoning_tools.py) | The think tool returned reasoning content in both modes. An injected error raised RunStatusError. |
| [cerebras_reasoning_tools.py](cerebras_reasoning_tools.py) | Import passed. Execution skipped without `cerebras-cloud-sdk`. |
| [claude_reasoning_tools.py](claude_reasoning_tools.py) | Observed streamed fixture output. |
| [gemini_finance_agent.py](gemini_finance_agent.py) | Observed streamed fixture output. |
| [gemini_reasoning_tools.py](gemini_reasoning_tools.py) | Observed streamed fixture output. |
| [groq_finance_agent.py](groq_finance_agent.py) | Observed streamed fixture output. |
| [ibm_watsonx_reasoning_tools.py](ibm_watsonx_reasoning_tools.py) | Import passed. Execution skipped without `ibm-watsonx-ai`. |
| [knowledge_tools.py](knowledge_tools.py) | In-memory Qdrant returned both rooms through a search tool call. |
| [llama_reasoning_tools.py](llama_reasoning_tools.py) | Import passed. Execution skipped without `llama-api-client`. |
| [memory_tools.py](memory_tools.py) | SQLite saved a preference and recalled it in another session. A second user had no match. |
| [ollama_reasoning_tools.py](ollama_reasoning_tools.py) | Import passed. Execution skipped without `ollama`. |
| [openai_reasoning_tools.py](openai_reasoning_tools.py) | Observed streamed fixture output. |
| [reasoning_tools.py](reasoning_tools.py) | Observed streamed fixture output. |
| [vercel_reasoning_tools.py (historical)](../../90_models/vercel/) | Observed streamed fixture output. |
| [workflow_tools.py](workflow_tools.py) | The workflow returned a draft. The writer received the title and notes with and without style metadata. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---
