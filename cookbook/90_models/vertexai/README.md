# Vertex AI

For the [Claude examples](claude/README.md), configure Application Default Credentials with access to the model. Set `ANTHROPIC_VERTEX_PROJECT_ID` and `CLOUD_ML_REGION` for an enabled project and region. Activate your environment at the repository root. Requests can incur charges.

```bash
uv pip install -e libs/agno "anthropic[vertex]"
```

## Limit retries

The [retry example](retry.py) asks for a workshop title. It disables SDK retries and lets Agno retry temporary errors after one, two and four seconds. Add `--no-retries` to allow a single attempt.

```bash
python cookbook/90_models/vertexai/retry.py claude-sonnet-4-6
```
