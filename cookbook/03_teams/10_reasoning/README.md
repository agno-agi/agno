# Team reasoning

[Plan a workshop](reasoning_multi_purpose_team.py) with three specialists. The Researcher looks up the policy, the Calculator works out the credits and the Writer drafts a note. The team leader uses `ReasoningTools` and shares member interactions so each specialist can see the earlier work.

Run `./scripts/demo_setup.sh` from the repository root and set `OPENAI_API_KEY`. OpenAI embedding and model requests can incur charges. The example indexes a single policy in a temporary LanceDB table and removes it on exit.

```bash
uv pip install --python .venvs/demo/bin/python openai lancedb pyarrow
.venvs/demo/bin/python cookbook/03_teams/10_reasoning/reasoning_multi_purpose_team.py
```

Check the member responses. Twelve participants cost three credits each and instructors attend for free, so the organizer needs 36 credits. Change the participant count to 15. Append `--async` to stream the team response asynchronously.
