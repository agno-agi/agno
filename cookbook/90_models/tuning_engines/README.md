# Tuning Engines

Use a deployment alias enabled for your team. The example sends a hypothetical support incident to Tuning Engines and can incur charges.

## Configure access

Choose an [inference key](https://app.tuningengines.com/docs/inference-api) authorized for the alias and role you want to use. Keep management credentials separate. Set both values before running.

```bash
export TUNING_ENGINES_API_KEY="your-inference-key"
export TUNING_ENGINES_MODEL="your-enabled-alias"
```

The default API root is `https://api.tuningengines.com/v1`. Set `TUNING_ENGINES_BASE_URL` only to a trusted custom inference endpoint. It will receive the key and prompt.

## Ask for an investigation plan

Run [basic.py](basic.py) from the Agno repository root with a Python environment active.

```bash
uv pip install -U agno openai
python cookbook/90_models/tuning_engines/basic.py
```

Look for three checks to distinguish a rise in request volume from longer prompts. The script asks for suggestions without retrieving your tenant’s traces. Try a different approved alias and compare the answers.
