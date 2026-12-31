# OpenAI Decisions

Classify a checkout outage with one request. Set `OPENAI_API_KEY` and check access to `gpt-6-luna`. The Decisions API needs `openai>=3.26.0`. Run one example at a time from the repository root in an active environment. Each request can incur charges.

## Ask three questions

```bash
uv pip install -U "agno[openai-decisions]"
python cookbook/90_models/openai/decisions/basic.py
```

In [basic.py](basic.py), compare the urgency probability, the distribution across teams and the severity rating. Change the ticket to a question about a refund and see how the probabilities change.

## Fill a Pydantic schema

```bash
python cookbook/90_models/openai/decisions/schema.py
```

The [schema example](schema.py) turns the fields of `Ticket` into questions. Compare the filled ticket with the probabilities printed underneath it.

By default, a refusal stops the script and identifies the question. Add `--allow-refusals` to accept `None` for a declined severity rating. Urgency and area are required and a refusal for either field still stops the script. Try a ticket that describes a billing issue without mentioning its impact.

Both scripts accept `--async` for a single asynchronous request.
