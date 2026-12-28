# Agent guardrails

## Stop a request before a model call

Start with four sample requests that fail local checks. Install the OpenAI package so the agent can load its model. These commands need no API key. Run from the repository root in an activated environment.

```bash
uv pip install -e libs/agno openai
python cookbook/02_agents/07_guardrails/custom_guardrail.py
python cookbook/02_agents/07_guardrails/pii_detection.py
python cookbook/02_agents/07_guardrails/prompt_injection.py
python cookbook/02_agents/07_guardrails/mixed_hooks.py
```

Look for `ERROR` on each run. The [fractions tutor](custom_guardrail.py) rejects a request for an answer key. The [receipt example](pii_detection.py) blocks an email address. The [science example](prompt_injection.py) catches a configured phrase. [Mixed hooks](mixed_hooks.py) prints the length of the question before checking for personal information.

These checks can miss variations and block harmless messages. Use synthetic inputs throughout.

## Compare with an accepted question

Set `OPENAI_API_KEY` for the remaining examples. OpenAI receives accepted requests and model calls can incur charges.

```bash
python cookbook/02_agents/07_guardrails/custom_guardrail.py --hint
python cookbook/02_agents/07_guardrails/pii_detection.py --mask
python cookbook/02_agents/07_guardrails/prompt_injection.py "Why is the sky blue?"
python cookbook/02_agents/07_guardrails/mixed_hooks.py --clean
```

Compare the hint with the blocked answer-key request. With `--mask`, the receipt example replaces the matching email address with asterisks before the model sees the question. With `--clean`, the script leaves the address out entirely. No email is sent.

## Check the answer before displaying it

[Output guardrail](output_guardrail.py) rejects replies shorter than 20 characters. Raise the minimum to see the failure path. A failed run can still contain the original text. The example checks the status and prints only a completed reply.

```bash
python cookbook/02_agents/07_guardrails/output_guardrail.py
```

## Check a research request

[Combine three guardrails](research_guardrails.py) and compare the ordinary research question with three blocked inputs. Only the first question should reach the model.

```bash
python cookbook/02_agents/07_guardrails/research_guardrails.py
```

## Moderate a classroom question

```bash
python cookbook/02_agents/07_guardrails/openai_moderation.py
python cookbook/02_agents/07_guardrails/openai_moderation.py --focused
```

The first command checks all moderation categories before the agent answers. A policy rejection or an unavailable check stops the run before generation. Look for `COMPLETED` and an answer, or `ERROR` without an answer. The second command checks only the `violence` and `hate` flags for the sample text. Other flags alone can pass in this mode.

To include a picture, use `--image classroom.jpg` with a public, non-sensitive JPEG you can share. This uploads the image to OpenAI for moderation and, if accepted, generation. Images always use the default categories.

`RequiredModeration` converts service failures into `InputCheckError` so the run stops. The example uses `arun()` throughout. If you also use `run()`, create a separate instance for it. Agno chooses the hook methods on each instance’s first run.

## Check both sides of a run with DeepKeep

Install the integration and set `OPENAI_API_KEY`, `DEEPKEEP_API_KEY` and `DEEPKEEP_BASE_URL` privately. Set `DEEPKEEP_INPUT_MODEL` and `DEEPKEEP_OUTPUT_MODEL` to your two firewall IDs. DeepKeep receives the sample text for checks. OpenAI receives the accepted question. Both services may incur charges. Use sample data.

```bash
uv pip install agno-deepkeep
python cookbook/02_agents/07_guardrails/deepkeep_ai_firewall.py
```

Check the status before reading the reply. Test a second sample covered by your policy and compare the firewall logs. The script displays the answer only for a completed run. A completed run alone cannot confirm that a remote check succeeded.
