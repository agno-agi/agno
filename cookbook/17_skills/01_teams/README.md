# Delegate the cart fix

[delegate_fix.py](delegate_fix.py) gives the team leader the two local skills.
The leader uses the review guide and can run the style checker. The Implementer
receives the original function and the findings, then proposes code and a test.
The leader can use the Git helper to draft a subject. It leaves Git unchanged.

From the repository root, install `agno` and `openai` and set `OPENAI_API_KEY`.
This sends the sample code to OpenAI, can execute the bundled Python helpers
and can incur charges for several model calls.

```bash
python cookbook/17_skills/01_teams/delegate_fix.py
```

Look for a test that expects 30 for a single line with price 15 and quantity 2.
Check that the fix multiplies price by quantity. Try adding a second line and
check whether the proposed test covers both. You can also [run the helpers
offline](../README.md#try-the-helpers-offline).
