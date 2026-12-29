# Scoring a refund policy answer

Run both examples from the repository root with the development environment installed.

## 1. Inspect tool execution offline

```bash
.venv/bin/python cookbook/09_evals/scorers/01_tool_results.py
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

Expect one schema warning per execution path for the deliberately invalid value.
The example also checks an ordinary tool, edits a live result to invalidate its
verdict, and checks the answer with output, citation and custom code scorers.
The final line should read `All sync, async and replay checks passed.`

## 2. Grade a real answer with OpenAI

With `OPENAI_API_KEY` exported, run the following command. It sends synthetic
refund data to OpenAI and incurs API charges.

```bash
.venv/bin/python cookbook/09_evals/scorers/02_live_scorers.py
```

If your key is in the repository's local `.env`, you can load it for this command only.

```bash
.venv/bin/python -m dotenv -f .env run -- .venv/bin/python cookbook/09_evals/scorers/02_live_scorers.py
```

The agent calls a typed tool and cites the policy. All five checks should pass.
The numeric judge needs at least 8 out of 10. Its displayed value is normalized
to the range 0 to 1. Exact scores and explanations can vary.

The script then changes 30 days to 60 days without changing the link.
The citation check still passes. The final grounding verdict should be `False`
and explain the contradiction. Grounding uses the local reference sentence.
The example domain is illustrative and no web page is fetched.
