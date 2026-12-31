# Prompt Comparison

Compare pass-rate summaries before and after an instruction edit. Prompts are
part of the environment, so these runs have different environment fingerprints
and cannot be passed to `EnvironmentDiff`.

## Files

- `compare_prompts.py` — place two prompt summaries side by side.
- `instruction_detail.py` — compare terse and step-checking instructions and
  demonstrate the fingerprint guard.
- `format_constraint.py` — compare concise and explanation-bearing response
  instructions under the same typed answer schema.

## When to use

Use this for experiments where the prompt itself is the independent variable.
Treat the result as two separate environment measurements, not as a policy-only
diff. For a valid `EnvironmentDiff`, use
[`14_environment_diff/`](../14_environment_diff/); for model request settings,
continue to [`16_policy_settings/`](../16_policy_settings/).

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every example uses `gpt-6.1-terra` through
`OpenAIResponses`.

```bash
python cookbook/22_environments/15_prompt_comparison/compare_prompts.py
python cookbook/22_environments/15_prompt_comparison/instruction_detail.py
python cookbook/22_environments/15_prompt_comparison/format_constraint.py
```
