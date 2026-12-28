# Scoring a refund policy answer

Run both examples from the repository root with the [demo environment](../README.md#try-it-offline) installed.

## 1. Inspect tool execution offline

```bash
.venvs/demo/bin/python cookbook/20_evals/01_scorers/tool_results.py
```

The provider responses are scripted. Agno runs real tools through both `Agent.run` and
`Agent.arun`. No API key or database is needed. The script serializes each run to
JSON and reloads it in memory.

The lookup returns two representations. Its structured object is `{"days": 30}`.
The model can receive either the sentence “Refunds take 30 days.” or the JSON text.
Both satisfy the live check. Only the JSON text can be checked against the schema
after reloading.

| Scenario | Live by name | Replay by name | Replay with schema |
| --- | --- | --- | --- |
| prose | True | False | False |
| json | True | False | True |
| invalid | False | False | False |
| error | False | False | False |

Use `expected_tools=["lookup"]` to require the call. Add `validate_results=["lookup"]`
to check the live verdict, or `validate_results={"lookup": Policy}` to validate
recorded JSON directly. The latter checks the saved text, which may differ from
the original structured object.

The invalid scenario deliberately returns text for a numeric field. Look for a schema warning. The example also edits a live result to invalidate its verdict and checks the answer with output, citation and custom code scorers. Change the return period to see how those checks respond. The final line reports the asynchronous JSON score.

## 2. Grade a real answer with OpenAI

With `OPENAI_API_KEY` exported, run the following command. It sends synthetic
refund data to OpenAI and incurs API charges.

```bash
.venvs/demo/bin/python cookbook/20_evals/01_scorers/live_scorers.py
```

The agent calls a typed tool and cites the policy. All five checks should pass.
The numeric judge needs at least 8 out of 10. Its displayed value is normalized
to the range 0 to 1. Exact scores and explanations can vary.

The script then changes 30 days to 60 days without changing the link.
The citation check still passes. The final grounding verdict should be `False`
and explain the contradiction. Grounding uses the local reference sentence.
The example domain is illustrative and no web page is fetched.
