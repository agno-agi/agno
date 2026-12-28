# Model providers

Start with one question. Open the [provider guide](#providers) for your model, install its SDK and set the required credentials. Run the examples from the repository root in an active Python environment. Hosted requests, uploads and searches can incur charges.

## Stream a short story

For [OpenAI Responses](openai/responses/basic.py), set `OPENAI_API_KEY` and run the following commands.

```bash
uv pip install agno openai
python cookbook/90_models/openai/responses/basic.py --stream
```

Watch for a two-sentence mystery about a library book. Remove `--stream` to wait for the complete story or add `--async` to use the asynchronous client.

To run locally, follow the [Ollama guide](ollama/). To see how requests travel through an HTTP client, [trace two requests](clients/) and match each response to its request ID.

## Providers

Choose a guide for setup instructions or open a script to see the code. For model features, jump to [retries](#try-a-request-with-retries), [typed responses](#compare-typed-responses) or [history and retrieval](#try-chat-history-and-retrieval).

| Guide | First script | Setup |
| --- | --- | --- |
| [AI/ML API](aimlapi/) | [basic.py](aimlapi/basic.py) | `AIMLAPI_API_KEY` |
| [Anthropic Claude](anthropic/) | [basic.py](anthropic/basic.py) | `ANTHROPIC_API_KEY` |
| [Amazon Bedrock](aws/) | [bedrock/basic.py](aws/bedrock/basic.py) | AWS credentials, region and model access |
| [Azure](azure/) | [openai/basic.py](azure/openai/basic.py) | Azure OpenAI endpoint, key and deployment |
| [Cerebras native SDK](cerebras/) | [basic.py](cerebras/basic.py) | `CEREBRAS_API_KEY` |
| [Cerebras via OpenAI SDK](cerebras_openai/) | [basic.py](cerebras_openai/basic.py) | `CEREBRAS_API_KEY` |
| [Custom HTTP client](clients/) | [http_client_caching.py](clients/http_client_caching.py) | `OPENAI_API_KEY` |
| [Cloudflare AI Gateway](cloudflare/) | [basic.py](cloudflare/basic.py) | Gateway ID, account ID and API token |
| [Cohere](cohere/) | [basic.py](cohere/basic.py) | `CO_API_KEY` |
| [CometAPI](cometapi/) | [basic.py](cometapi/basic.py) | `COMETAPI_KEY` |
| [DashScope](dashscope/) | [basic.py](dashscope/basic.py) | `DASHSCOPE_API_KEY` |
| [DeepInfra](deepinfra/) | [basic.py](deepinfra/basic.py) | `DEEPINFRA_API_KEY` |
| [DeepSeek](deepseek/) | [basic.py](deepseek/basic.py) | `DEEPSEEK_API_KEY` |
| [Fireworks](fireworks/) | [basic.py](fireworks/basic.py) | `FIREWORKS_API_KEY` |
| [FlexAI](flexai/) | [basic.py](flexai/basic.py) | `FLEXAI_API_KEY` |
| [Google Gemini](google/) | [gemini/basic.py](google/gemini/basic.py) | `GOOGLE_API_KEY` |
| [Groq](groq/) | [basic.py](groq/basic.py) | `GROQ_API_KEY` |
| [Heabsy](heabsy/) | [basic.py](heabsy/basic.py) | `HEABSY_API_KEY` |
| [Hugging Face](huggingface/) | [basic.py](huggingface/basic.py) | `HF_TOKEN` |
| [IBM watsonx.ai](ibm/) | [watsonx/basic.py](ibm/watsonx/basic.py) | Project ID, regional endpoint and API key |
| [Inception Labs](inception/) | [basic.py](inception/basic.py) | `INCEPTION_API_KEY` |
| [InternLM](internlm/) | [retry.py](internlm/retry.py) | `INTERNLM_API_KEY` and a model ID |
| [LangDB](langdb/) | [basic.py](langdb/basic.py) | Project ID, API key and model ID |
| [LiteLLM SDK](litellm/) | [basic_gpt.py](litellm/basic_gpt.py) | `OPENAI_API_KEY` for the GPT example |
| [LiteLLM proxy](litellm_openai/) | [basic.py](litellm_openai/basic.py) | Local proxy with upstream credentials |
| [llama.cpp](llama_cpp/) | [basic.py](llama_cpp/basic.py) | Local GGUF model |
| [llmman](llmman/) | [basic.py](llmman/basic.py) | Local model |
| [LM Studio](lmstudio/) | [basic.py](lmstudio/basic.py) | Local server with a loaded model |
| [Meta Llama](meta/) | [llama/basic.py](meta/llama/basic.py) | `LLAMA_API_KEY` |
| [MiniMax](minimax/) | [basic.py](minimax/basic.py) | `MINIMAX_API_KEY` |
| [Mistral](mistral/) | [basic.py](mistral/basic.py) | `MISTRAL_API_KEY` |
| [Moonshot](moonshot/) | [basic.py](moonshot/basic.py) | `MOONSHOT_API_KEY` |
| [N1N](n1n/) | [basic.py](n1n/basic.py) | `N1N_API_KEY` |
| [Nebius Token Factory](nebius/) | [basic.py](nebius/basic.py) | `NEBIUS_API_KEY` and `NEBIUS_MODEL_ID` |
| [Neosantara](neosantara/) | [basic.py](neosantara/basic.py) | `NEOSANTARA_API_KEY` |
| [Nexus](nexus/) | [basic.py](nexus/basic.py) | Local gateway with `ANTHROPIC_API_KEY` |
| [NVIDIA](nvidia/) | [basic.py](nvidia/basic.py) | `NVIDIA_API_KEY` |
| [Ollama](ollama/) | [chat/basic.py](ollama/chat/basic.py) | Local server and downloaded model |
| [OpenAI Responses](openai/) | [responses/basic.py](openai/responses/basic.py) | `OPENAI_API_KEY` |
| [OpenAI-compatible endpoints](openai_like/) | [chat_completions.py](openai_like/chat_completions.py) | `TOGETHER_API_KEY` and `TOGETHER_MODEL_ID` for Chat Completions, or local Ollama for Open Responses |
| [OpenRouter](openrouter/) | [chat/basic.py](openrouter/chat/basic.py) | `OPENROUTER_API_KEY` |
| [Perplexity](perplexity/) | [basic.py](perplexity/basic.py) | `PERPLEXITY_API_KEY` |
| [Portkey](portkey/) | [basic.py](portkey/basic.py) | `PORTKEY_API_KEY` and `PORTKEY_MODEL_ID` |
| [Ramp Router](ramp/) | [basic.py](ramp/basic.py) | `RAMP_ROUTER_API_KEY` |
| [Requesty](requesty/) | [basic.py](requesty/basic.py) | `REQUESTY_API_KEY` |
| [SambaNova](sambanova/) | [basic.py](sambanova/basic.py) | `SAMBANOVA_API_KEY` |
| [Sarvam AI](sarvam/) | [basic.py](sarvam/basic.py) | `SARVAM_API_KEY` |
| [SiliconFlow](siliconflow/) | [basic.py](siliconflow/basic.py) | `SILICONFLOW_API_KEY` and the matching region |
| [Synthorai](synthorai/) | [basic.py](synthorai/basic.py) | `SYNTHORAI_API_KEY` |
| [Together](together/) | [basic.py](together/basic.py) | `TOGETHER_API_KEY` and `TOGETHER_MODEL_ID` |
| [TokenLab](tokenlab/) | [basic.py](tokenlab/basic.py) | `TOKENLAB_API_KEY` |
| [TrustedRouter](trustedrouter/) | [basic.py](trustedrouter/basic.py) | `TRUSTEDROUTER_API_KEY` |
| [Tuning Engines](tuning_engines/) | [basic.py](tuning_engines/basic.py) | `TUNING_ENGINES_API_KEY` and `TUNING_ENGINES_MODEL` |
| [TypeSafe](typesafe/) | [basic.py](typesafe/basic.py) | `TYPESAFE_API_KEY` |
| [Vercel v0](vercel/) | Archive | Retired endpoint. See the archive for historical scripts. |
| [Vertex AI](vertexai/) | [claude/basic.py](vertexai/claude/basic.py) | Google application credentials, project and region |
| [vLLM](vllm/) | [basic.py](vllm/basic.py) | Local model server |
| [xAI](xai/) | [basic.py](xai/basic.py) | `XAI_API_KEY` |
| [Xiaomi MiMo](xiaomi/) | [basic.py](xiaomi/basic.py) | `MIMO_API_KEY` |
| [Y-API](yapi/) | [basic.py](yapi/basic.py) | `YAPI_API_KEY` |

## Try a request with retries

Set `OPENAI_API_KEY` in your environment. Both examples below use OpenAI Responses and can send real requests. Successful requests and retries may incur charges.

```bash
uv pip install agno openai
python cookbook/90_models/openai/responses/with_retries.py
```

The agent should answer the question on the first attempt. If the provider reports temporary failures such as HTTP 429 or 503, Agno can retry three times. With exponential backoff and a one-second starting delay, the waits are one, two and four seconds. Set `retries=0` to disable model retries in Agno.

### Compare retry settings

For the other providers, pass a model ID your account or local server supports. Use the provider’s client package and credentials. Hosted requests can incur charges. The script asks for one workshop title. Most successful calls finish on the first attempt. The optional `--no-retries` flag disables Agno’s retries. Provider SDKs and gateways can also retry requests.

For [SiliconFlow](siliconflow/), also pass `--region global` or `--region china` to match the region that issued your key.

For example, install `anthropic` and set `ANTHROPIC_API_KEY`. Both commands below send a request to Claude.

```bash
python cookbook/90_models/anthropic/retry.py claude-sonnet-4-6
python cookbook/90_models/anthropic/retry.py claude-sonnet-4-6 --no-retries
```

## Try an intentional error

The [OpenAI example](openai/responses/retry.py) deliberately sends an invalid ID. Set `OPENAI_API_KEY` before running it.

```bash
python cookbook/90_models/openai/responses/retry.py
```

You can also pass an invalid ID to the Claude example. Look for a model error. Agno stops when the adapter reports HTTP 400 or 404. Some services return different statuses or check the model name before making a request.

## Compare typed responses

The [OpenAI Responses example](openai/responses/structured_output.py) sends three paid requests with the same movie prompt. Set `OPENAI_API_KEY` first.

```bash
python cookbook/90_models/openai/responses/structured_output.py
```

Compare JSON mode with strict and guided schema output. Change the setting from New York to another city. The [Cerebras](cerebras/structured_output.py) example also compares strict and guided schema settings.

### Choose a provider and output mode

Each example prints a validated movie pitch. Install the provider client and set up credentials before running it. Check that your deployment supports the requested format. Hosted calls can incur charges.

| Example | What to compare |
| --- | --- |
| [Cloudflare](cloudflare/structured_output.py), [LangDB](langdb/structured_output.py), [LiteLLM](litellm/structured_output.py), [OpenRouter](openrouter/chat/structured_output.py) | Two requests compare JSON object mode and schema output. |
| [Cohere](cohere/structured_output.py) and [Mistral](mistral/structured_output.py) | Synchronous and asynchronous movie pitches. Mistral can send queries to an external search service through `ddgs`. |
| [Vertex AI](vertexai/claude/structured_output.py) | Use `--stream` to see run events for one request. Agno validates the complete movie script before printing it. |
| [Classic Azure AI Foundry](azure/ai_foundry/structured_output.py) | Set `AZURE_FOUNDRY_DEPLOYMENT` for your existing deployment. Agno describes the schema in the prompt and parses the response locally. |
| [MiniMax](minimax/structured_output.py) | MiniMax returns text and Pydantic validates the JSON locally. |
| [Nebius](nebius/structured_output.py) and [Together](together/structured_output.py) | Set `NEBIUS_MODEL_ID` for a model with schema support or `TOGETHER_STRUCTURED_MODEL_ID` for JSON object mode. |
| [Portkey](portkey/structured_output.py) | Set `PORTKEY_API_KEY` and choose your account’s model route with `PORTKEY_MODEL_ID`. |

## Classify a support ticket

Ask three questions in a single decision request. Is the ticket urgent? Which team owns it? How severe is the impact? Compare the probabilities from [Gemini](google/gemini_decisions/), [OpenAI](openai/decisions/), [Perplexity](perplexity/README.md#decisions-api) or [TypeSafe](typesafe/). Check the provider setup before running a script.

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

### Find a sample by provider

Run from the repository root in the demo environment. These scripts use [bundled files](../11_knowledge/assets/). Check model availability and only send files you have permission to share. Hosted calls can incur charges. For temporary SQLite history, install `sqlalchemy`.

| Provider | Additional packages | Setup |
| --- | --- | --- |
| [AI/ML API](aimlapi/image_agent.py) | `openai` | Set `AIMLAPI_API_KEY`. |
| [Anthropic](anthropic/image_input_bytes.py) | `anthropic` | Set `ANTHROPIC_API_KEY` for Claude Sonnet 4.6. |
| [Amazon Bedrock](aws/bedrock/image_agent_bytes.py) | `boto3` | Set `AWS_REGION` and configure AWS credentials for a role with Bedrock model access. |
| [Claude on Bedrock](aws/claude/image_agent.py) | `boto3 "anthropic[bedrock]"` | Set `AWS_REGION` and configure AWS credentials for a role that can invoke the Claude inference profile. |
| [Azure AI Foundry (classic)](azure/ai_foundry/image_agent.py) | `azure-ai-inference aiohttp` | Use an existing classic vision deployment. Set `AZURE_API_KEY`, `AZURE_ENDPOINT` and `AZURE_FOUNDRY_DEPLOYMENT`. |
| [Foundry](azure/ai_foundry/foundry_image.py) | `openai` | Set `FOUNDRY_API_KEY`, `FOUNDRY_DEPLOYMENT` and `FOUNDRY_BASE_URL` for the OpenAI-compatible endpoint ending in `/openai/v1`. |
| [Cohere](cohere/image_agent_bytes.py) | `cohere` | Set `CO_API_KEY` for Command A Vision. |
| [CometAPI](cometapi/image_agent.py) | `openai` | Set `COMETAPI_KEY`. |
| [DashScope](dashscope/image_agent_bytes.py) | `openai` | Set `DASHSCOPE_API_KEY` for the selected vision model. |
| [Google Gemini](google/gemini/image_input.py) | `google-genai` | Set `GOOGLE_API_KEY` and leave `GOOGLE_GENAI_USE_VERTEXAI` unset. |
| [Groq](groq/image_agent.py) | `groq` | Set `GROQ_API_KEY`. Confirm the selected model accepts images. |
| [IBM watsonx.ai](ibm/watsonx/image_agent_bytes.py) | `ibm-watsonx-ai` | Set `IBM_WATSONX_API_KEY` and `IBM_WATSONX_PROJECT_ID`. Use `IBM_WATSONX_URL` for your region and confirm Mistral Small 3.1 vision access. |
| [LiteLLM](litellm/image_agent.py) | `litellm openai` | Set `OPENAI_API_KEY` for the underlying OpenAI model. |
| [LiteLLM proxy](litellm_openai/audio_input_agent.py) | `"litellm[proxy]" openai` | Start a local proxy with `litellm --model gpt-audio --host 127.0.0.1 --port 4000` and `OPENAI_API_KEY` in its environment. Set `LITELLM_API_KEY` for the client. |
| [Meta Llama](meta/llama/image_input_bytes.py) | `llama-api-client` | Set `LLAMA_API_KEY` for the native Llama API. |
| [Meta Llama (compatible endpoint)](meta/llama_openai/image_input_bytes.py) | `llama-api-client openai` | Set `LLAMA_API_KEY` for the OpenAI-compatible Llama endpoint. |
| [Mistral](mistral/image_bytes_input_agent.py) | `"mistralai>=2.0.0" "httpx2!=2.16.1"` | Set `MISTRAL_API_KEY` for Ministral 14B. |
| [Ollama](ollama/chat/image_agent.py) | `ollama` | Start a local Ollama server with the named model already installed. |
| [Together](together/image_agent.py) | `openai` | Set `TOGETHER_API_KEY` and set `TOGETHER_VISION_MODEL_ID` to an image-capable model available to your account. |
| [Claude on Vertex AI](vertexai/claude/image_input_bytes.py) | `"anthropic[vertex]"` | Configure Application Default Credentials. Set `ANTHROPIC_VERTEX_PROJECT_ID` and `CLOUD_ML_REGION` for a deployment with Claude Sonnet 4.6 access. |
| [xAI](xai/image_agent.py) | `openai` | Set `XAI_API_KEY` and confirm your deployment supports image input with `grok-4.5`. |

## Other examples

Examples that use web search, finance tools or a remote MCP server can send data to those services. The [OpenAI search example](openai/responses/websearch_builtin_tool.py) gives the agent a save tool in a new temporary folder and prints the report path.

Look for `basic.py` for a first response, `tool_use.py` for function calling and `structured_output.py` for typed data. Available examples vary by provider.
