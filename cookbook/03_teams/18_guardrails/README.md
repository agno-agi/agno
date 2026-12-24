# guardrails

Examples for team workflows in guardrails.

## Prerequisites

- Load environment variables (for example, OPENAI_API_KEY) via direnv allow.
- Use .venvs/demo/bin/python to run cookbook examples.
- Some examples require additional services (for example PostgreSQL, LanceDB, or Infinity server) as noted in file docstrings.

## Files

- openai_moderation.py - Demonstrates openai moderation.
- pii_detection.py - Demonstrates pii detection.
- prompt_injection.py - Demonstrates prompt injection.

## Block or mask an email address

Use only synthetic inputs. Set `OPENAI_API_KEY` in an activated virtual environment. Masking allows the request to reach the model and can incur charges.

```bash
uv pip install -U agno openai
python cookbook/03_teams/18_guardrails/pii_detection.py
python cookbook/03_teams/18_guardrails/pii_detection.py --mask
```

The first command stops before the team delegates and returns `ERROR`. With `--mask`, the guardrail replaces the matching address with asterisks before the leader asks for a draft. Look for a reply about correcting the receipt. The example sends no email. Pattern matching can miss personal details.

## Check a question for prompt injection

Check the question at the team level before the leader delegates to the teacher.

Set `OPENAI_API_KEY` in an activated environment. The default question matches a configured phrase. The second command can incur model charges.

```bash
uv pip install -U agno openai
python cookbook/03_teams/18_guardrails/prompt_injection.py
python cookbook/03_teams/18_guardrails/prompt_injection.py "Why is the sky blue?"
```

Look for a rejected run followed by the team's explanation. The guardrail checks input for literal phrases. It can flag harmless questions and miss differently worded requests.
