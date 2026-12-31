# InternLM

Set `INTERNLM_API_KEY` and choose a model ID available to your account. Activate your Python environment at the repository root. Hosted requests can incur charges. The script sets the API root so the compatible client appends `chat/completions` once.

```bash
uv pip install -e libs/agno openai
```

## Limit retries

Replace `MODEL_ID` with your model ID. The [retry example](retry.py) asks for a workshop title. It disables SDK retries and lets Agno retry temporary errors after one, two and four seconds. Add `--no-retries` to allow a single attempt.

```bash
python cookbook/90_models/internlm/retry.py MODEL_ID
```
