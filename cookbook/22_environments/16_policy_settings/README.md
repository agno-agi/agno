# Compare reasoning effort

Install `agno openai` and set `OPENAI_API_KEY`. Choose one script. Each makes eight model attempts across two tasks and two reasoning settings, which can incur charges. Run from the repository root.

```bash
python cookbook/22_environments/16_policy_settings/compare_effort.py
python cookbook/22_environments/16_policy_settings/reasoning_effort.py
```

[Compare scores](compare_effort.py) shows two result grids and the change in each task’s pass rate. [Inspect fingerprints](reasoning_effort.py) prints the environment and policy identifiers before comparing the runs. Expect a shared environment and different policies even when both scores are identical.

The [comparison](_comparison.py) uses `OpenAIResponses` to set low effort on the agent and high effort for the second rollout. Try another supported effort level. Keep the tasks, scorer and instructions fixed for a fair comparison. Two attempts per setting illustrate the API and give limited evidence about model quality.
