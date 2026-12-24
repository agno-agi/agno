# Team guardrails

## Moderate a classroom question

Run from the repository root in an activated environment. Install the dependencies and set `OPENAI_API_KEY`. Model requests can incur charges. Use sample data.

```bash
uv pip install -e libs/agno openai
```

```bash
python cookbook/03_teams/18_guardrails/openai_moderation.py
python cookbook/03_teams/18_guardrails/openai_moderation.py --focused
```

The first command checks all moderation categories before the team leader can consult the science teacher. A policy rejection or an unavailable check stops the run before generation. Look for `COMPLETED` and an answer, or `ERROR` without an answer. The second command checks only the `violence` and `hate` flags for the sample text. Other flags alone can pass in this mode.

To include a picture, use `--image classroom.jpg` with a public, non-sensitive JPEG you can share. This uploads the image to OpenAI for moderation and, if accepted, generation. Images always use the default categories.

`RequiredModeration` converts service failures into `InputCheckError` so the run stops. The example uses `arun()` throughout. If you also use `run()`, create a separate instance for it. Agno chooses the hook methods on each instance’s first run.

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
