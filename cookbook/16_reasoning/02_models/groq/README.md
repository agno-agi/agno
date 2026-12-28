# Groq

Install `groq` and set `GROQ_API_KEY`. The timed and DeepSeek-assisted examples also need `openai` and `DEEPSEEK_API_KEY`. GPT-OSS with Claude instead needs `anthropic` and `ANTHROPIC_API_KEY`. The second provider can receive the first provider's output. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/groq/fast_reasoning.py
```

Both results should be 1081. Change the factors and update the Python check. These timings include different models, providers and numbers of calls, so they cannot isolate reasoning overhead.

## Compare decimals at medium effort

[GPT-OSS alone](gpt_oss.py) needs only Groq. Check that 9.90 exceeds 9.11. Add a trailing zero to the shorter decimal and ask again.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/groq/gpt_oss.py
```

The adapter returns the answer without mapping the provider’s separate reasoning field. In the [Claude example](gpt_oss_plus_claude.py), Agno sends the GPT-OSS answer text to Claude for the second stage.

## Examples

- [compare_decimals.py](compare_decimals.py) — Use DeepSeek to help Qwen compare two decimals.
- [fast_reasoning.py](fast_reasoning.py) — Time a direct Groq request and a two-provider request.
- [gpt_oss_plus_claude.py](gpt_oss_plus_claude.py) — Use GPT-OSS on Groq for reasoning and Claude for the answer.
