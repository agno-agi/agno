# Groq

Install `groq` and set `GROQ_API_KEY`. The timed and decimal examples also need `openai` and `DEEPSEEK_API_KEY`. GPT-OSS with Claude instead needs `anthropic` and `ANTHROPIC_API_KEY`. The second provider can receive the first provider's output. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/models/groq/fast_reasoning.py
```

Both results should be 1081. Change the factors and update the Python check. These timings include different models, providers and numbers of calls, so they cannot isolate reasoning overhead.

## Examples

- [9_11_or_9_9.py](9_11_or_9_9.py) — Use DeepSeek to help Qwen compare two decimals.
- [fast_reasoning.py](fast_reasoning.py) — Time a direct Groq request and a two-provider request.
- [gpt_oss_plus_claude.py](gpt_oss_plus_claude.py) — Use GPT-OSS on Groq for reasoning and Claude for the answer.
