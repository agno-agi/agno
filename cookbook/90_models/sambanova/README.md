# SambaNova

Set `SAMBANOVA_API_KEY` and confirm your account can use `Meta-Llama-3.3-70B-Instruct`. Requests can incur charges. Run from the Agno repository root with your virtual environment active.

## Choose a response mode

[Basic](basic.py) streams a two-sentence mystery about a missing train ticket. Add `--buffered` to wait for the full reply. Add `--async` to use the asynchronous client. Each invocation runs one mode.

```bash
uv pip install -U agno openai
python cookbook/90_models/sambanova/basic.py
```

## Limit retries

[Retry](retry.py) asks for a workshop title. Agno can retry up to three times after a transient failure. The example disables SDK retries to keep the total to four client attempts. Add `--no-retries` for a single attempt.

```bash
python cookbook/90_models/sambanova/retry.py Meta-Llama-3.3-70B-Instruct
```

Check [SambaNova’s compatibility notes](https://community.sambanova.ai/t/open-ai-compatibility/195) before adding request options.
