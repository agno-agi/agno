# Model Providers

Examples for all supported LLM providers in Agno.

## Providers

| Provider | Description | API Key |
|:---------|:------------|:--------|
| **OpenAI** | GPT-4, gpt-5.6-luna, o1, o3 | `OPENAI_API_KEY` |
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
| **IteraCompute** | Unified OpenAI-compatible AI gateway (DeepSeek V4.1, GLM-5.3, Kimi K3) | `ITERACOMPUTE_API_KEY` |

## Getting Started

```bash
# Install provider
uv pip install agno openai

# Set API key
export OPENAI_API_KEY=your-key

# Run example
python cookbook/90_models/openai/chat/basic.py
```

## Common Patterns

Each provider folder contains:
- `basic.py` - Simple completion
- `streaming.py` - Streaming responses
- `tool_use.py` - Function calling
- `structured_output.py` - Pydantic output
