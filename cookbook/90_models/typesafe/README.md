# TypeSafe Jev

Decide who should handle a checkout outage. Jev answers three questions in one request. You get an urgency probability, a team and a severity rating.

Set `TYPESAFE_API_KEY` for the hosted examples. Run one command at a time from the repository root in an active Python environment. Hosted requests can incur charges.

```bash
uv pip install agno
python cookbook/90_models/typesafe/basic.py
```

Compare the probabilities for billing, technical support and sales. In [basic.py](basic.py), replace the outage with a question about an invoice and see which team Jev picks.

## Triage three tickets concurrently

```bash
python cookbook/90_models/typesafe/async_basic.py
```

The [async example](async_basic.py) sends three requests and prints the decisions in ticket order. Compare the duplicate payment, API outage and discount request.

## Get a typed ticket from an agent

```bash
python cookbook/90_models/typesafe/agent_triage.py
```

The [agent](agent_triage.py) asks one question per field of its output schema in a single request. Compare the filled `Ticket` in `run.content` with the probabilities in `run.decisions`. Add `--async` to run the same example asynchronously.

## Moderate forum posts and inspect the session

The [guardrail example](agent_with_guardrail.py) sends two posts to Jev. A pre-hook rejects the blank post before calling Jev.

```bash
uv pip install sqlalchemy
python cookbook/90_models/typesafe/agent_with_guardrail.py
```

Look for two completed runs and an `Empty post` error. The session includes all three attempts. The script closes and removes its temporary SQLite database on exit.

## Use a local decision server

[Self-hosted decisions](self_hosted.py) sends a prompt injection check to `http://127.0.0.1:30000/v1/systemone`. You can run it without a TypeSafe key. You need a compatible server and enough memory for the model.

For example, in a separate environment with SGLang installed, start the server below. This can download a large checkpoint.

```bash
python -m sglang.launch_server --model-path perplexity-ai/pplx-decider-v1-27b --port 30000
```

When the server is ready, run the following command in your cookbook environment.

```bash
python cookbook/90_models/typesafe/self_hosted.py
```

Look for the probability of a prompt injection attempt. Replace the test input with an ordinary question and compare the scores. Stop the local server with Ctrl+C.
