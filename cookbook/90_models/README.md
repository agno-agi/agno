# Model Providers

Choose a provider, install its client and try a single example. Check the provider's README for required credentials, local services and optional tools.

## Providers

| Provider | Description | API Key |
|:---------|:------------|:--------|
| **OpenAI** | OpenAI Responses | `OPENAI_API_KEY` |
| **Anthropic** | Claude 3.5, Claude Opus | `ANTHROPIC_API_KEY` |
| **Google** | Gemini Pro, Flash | `GOOGLE_API_KEY` |
| **AWS Bedrock** | Claude, Llama on AWS | AWS credentials |
| **Azure OpenAI** | OpenAI on Azure | `AZURE_*` |
| **Groq** | Fast Llama, Mixtral | `GROQ_API_KEY` |
| **DeepSeek** | DeepSeek R1 reasoning | `DEEPSEEK_API_KEY` |
| **Mistral** | Mistral, Mixtral | `MISTRAL_API_KEY` |
| **Cohere** | Command R+ | `CO_API_KEY` |
| **Ollama** | Local models | Local |
| **LM Studio** | Local GUI | Local |
| **llama.cpp** | Local GGUF | Local |
| **llmman** | Local models as OCI artifacts | Local |
| **Tuning Engines** | Governed OpenAI-compatible endpoint | `TUNING_ENGINES_API_KEY` |
| **Sarvam** | Sarvam-105B, GLM-5.3, Gemma 4, DeepSeek V4.1 on Token Factory | `SARVAM_API_KEY` |

## Try a request with retries

Set `OPENAI_API_KEY` in your environment. Both examples below use OpenAI Responses and can send real requests. Successful requests and retries may incur charges.

```bash
uv pip install agno openai
python cookbook/90_models/openai/chat/with_retries.py
```

The agent should answer the question on the first attempt. If the provider reports temporary failures such as HTTP 429 or 503, Agno can retry three times. With exponential backoff and a one-second starting delay, the waits are one, two and four seconds. Set `retries=0` to disable model retries in Agno.

## Try an intentional error

The provider examples named `retry.py` use deliberately invalid model IDs. They illustrate why the type of error matters. Use the example for a provider you have configured.

```bash
python cookbook/90_models/openai/chat/retry.py
```

Look for a model error. Agno stops immediately when it receives HTTP 400 or 404. Providers can report the same mistake differently, and some SDKs have their own retry policy. Replace the invalid ID with one your account can access to try a normal request.

## Compare typed responses

The [OpenAI Responses example](openai/responses/structured_output.py) sends three paid requests with the same movie prompt. Set `OPENAI_API_KEY` first.

```bash
python cookbook/90_models/openai/responses/structured_output.py
```

Compare JSON mode with strict and guided schema output. Change the setting from New York to another city. The [Cerebras](cerebras/structured_output.py) and [Azure AI Foundry](azure/ai_foundry/structured_output.py) examples compare strict and guided output using their provider settings.

## Try chat history and retrieval

The OpenAI Responses examples below need `OPENAI_API_KEY` and make paid model or embedding requests. Run each from the repository root.

```bash
uv pip install agno openai sqlalchemy lancedb
python cookbook/90_models/openai/responses/db.py
python cookbook/90_models/openai/responses/memory.py
python cookbook/90_models/openai/responses/knowledge.py
```

- [Chat history](openai/responses/db.py) uses the first message to answer a follow-up. Look for two stored turns.
- [Memory](openai/responses/memory.py) carries a preference from lunch into a new dinner session. Memory and summary generation can make extra model calls.
- [Knowledge](openai/responses/knowledge.py) retrieves an inline recipe. Change the simmer time and run the script again.

These three scripts remove their temporary local data on exit. Other examples may use persistent storage. Check each provider's setup first.

## Compare local files and uploads

The examples send the selected data to the provider and can incur charges. Use the supplied samples first. Check what a file contains before substituting your own.

With `ANTHROPIC_API_KEY` set, compare a file path, raw bytes and a file ID. Each command should return the items and total from the same restaurant receipt.

```bash
uv pip install agno anthropic
python cookbook/90_models/anthropic/image_input_local_file.py
python cookbook/90_models/anthropic/image_input_bytes.py
python cookbook/90_models/anthropic/image_input_file_upload.py
```

The third script creates an upload and requests its deletion in a `finally` block. The [Gemini File Search examples](google/gemini/README.md#search-the-sample-files) also create temporary remote stores. If cleanup fails or you interrupt a script, check your provider account for remaining resources.

## Other examples

Examples that use web search, finance tools or a remote MCP server can send data to those services. The [OpenAI search example](openai/responses/websearch_builtin_tool.py) gives the agent a save tool in a new temporary folder and prints the folder path.

Look for `basic.py` for a first response, `tool_use.py` for function calling and `structured_output.py` for typed data. Available examples vary by provider.
