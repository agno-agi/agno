# Agent guardrails

## Moderate a classroom question

Run from the repository root in an activated environment. Install the dependencies and set `OPENAI_API_KEY`. Model requests can incur charges. Use sample data.

```bash
uv pip install -e libs/agno openai
```

```bash
python cookbook/02_agents/08_guardrails/openai_moderation.py
python cookbook/02_agents/08_guardrails/openai_moderation.py --focused
```

The first command checks all moderation categories before the agent answers. A policy rejection or an unavailable check stops the run before generation. Look for `COMPLETED` and an answer, or `ERROR` without an answer. The second command checks only the `violence` and `hate` flags for the sample text. Other flags alone can pass in this mode.

To include a picture, use `--image classroom.jpg` with a public, non-sensitive JPEG you can share. This uploads the image to OpenAI for moderation and, if accepted, generation. Images always use the default categories.

`RequiredModeration` converts service failures into `InputCheckError` so the run stops. The example uses `arun()` throughout. If you also use `run()`, create a separate instance for it. Agno chooses the hook methods on each instance’s first run.

## Log requests before screening

```bash
python cookbook/02_agents/08_guardrails/mixed_hooks.py
python cookbook/02_agents/08_guardrails/mixed_hooks.py --clean
```

Both commands print the request length first. The PII guardrail catches the example email in the first request before the model runs. The second command leaves the address out and asks for help finding a receipt.

Also see [custom checks](custom_guardrail.py), [output checks](output_guardrail.py) and the [DeepKeep firewall](deepkeep_ai_firewall.py).

## Check both sides of a run with DeepKeep

Install the integration and set `OPENAI_API_KEY`, `DEEPKEEP_API_KEY` and `DEEPKEEP_BASE_URL` privately. Set `DEEPKEEP_INPUT_MODEL` and `DEEPKEEP_OUTPUT_MODEL` to your two firewall IDs. DeepKeep receives the sample text for checks. OpenAI receives the accepted question. Both services may incur charges. Use sample data.

```bash
uv pip install -U agno agno-deepkeep openai
python cookbook/02_agents/08_guardrails/deepkeep_ai_firewall.py
```

Check the status before reading the reply. Test a second sample covered by your policy and compare the firewall logs. The script displays the answer only for a completed run. A completed run alone cannot confirm that a remote check succeeded.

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

## Stop an answer-key request

[custom_guardrail.py](custom_guardrail.py) screens the question before the tutor runs.

```bash
python cookbook/02_agents/08_guardrails/custom_guardrail.py
```

The default question contains `answer key`. Look for `ERROR` and a suggestion to ask for a hint. The phrase check is a teaching example and can miss reworded requests. Add `--hint` with `OPENAI_API_KEY` set to send a fractions question to OpenAI. This can incur charges.

## Check a research request

[Combine three guardrails](research_guardrails.py) and compare the ordinary research question with three blocked inputs. Only the first question should reach the model.

```bash
python cookbook/02_agents/08_guardrails/research_guardrails.py
```
