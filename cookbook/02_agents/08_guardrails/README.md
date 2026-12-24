# guardrails

Examples for input/output safety checks and policy enforcement.

## Files
- `custom_guardrail.py` - Demonstrates custom guardrail.
- `deepkeep_ai_firewall.py` - Demonstrates DeepKeep AI Firewall guardrails.
- `openai_moderation.py` - Demonstrates openai moderation.
- `output_guardrail.py` - Demonstrates output guardrail.
- `pii_detection.py` - Demonstrates pii detection.
- `prompt_injection.py` - Demonstrates prompt injection.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require optional local services (for example pgvector) or provider-specific API keys.

## Run
- `.venvs/demo/bin/python cookbook/02_agents/<directory>/<file>.py`

## Block or mask an email address

Use only synthetic inputs. Set `OPENAI_API_KEY` in an activated virtual environment. Masking allows the request to reach the model and can incur charges.

```bash
uv pip install -U agno openai
python cookbook/02_agents/08_guardrails/pii_detection.py
python cookbook/02_agents/08_guardrails/pii_detection.py --mask
```

The first command stops before the model call and returns `ERROR`. With `--mask`, the guardrail replaces the matching address with asterisks before the model sees the question. Look for a reply about correcting the receipt. The example sends no email. Pattern matching can miss personal details.

## Check a question for prompt injection

Check a science question before the model runs.

Set `OPENAI_API_KEY` in an activated environment. The default question matches a configured phrase. The second command can incur model charges.

```bash
uv pip install -U agno openai
python cookbook/02_agents/08_guardrails/prompt_injection.py
python cookbook/02_agents/08_guardrails/prompt_injection.py "Why is the sky blue?"
```

Look for a rejected run followed by a short explanation. The guardrail checks input for literal phrases. It can flag harmless questions and miss differently worded requests.
