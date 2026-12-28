# Find a team’s member calls

Choose one integration below. Use test data and a fresh Python process from the repository root. Install the Agno checkout and `openai`, then set `OPENAI_API_KEY`. The team can make several paid model requests per question and export your prompts and responses. The leader decides when to delegate.

## Traceloop

Install `traceloop-sdk` and set `TRACELOOP_API_KEY`. In `agno_team`, compare the printed member response count with the calls to Researcher and Writer.

```bash
python cookbook/24_observability/04_teams/traceloop_team.py
```

## Maxim

Install `maxim-py yfinance ddgs` and set `MAXIM_API_KEY` and `MAXIM_LOG_REPO_ID`. Ask about a public company’s stock price and then ask for recent news about it. The members can query Yahoo Finance and the web. Compare their traces with [one agent](../01_agent_sdks/maxim_agent.py). Maxim may omit a separate team leader span.

```bash
python cookbook/24_observability/04_teams/maxim_team.py
```

Type `exit` to end the conversation. The local history lives in memory. Traces sent to your project remain there.

## Langfuse

Install `openinference-instrumentation-agno opentelemetry-exporter-otlp-proto-http ddgs yfinance` and set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. The exporter uses the US collector. [Check your region](../03_langfuse/) before running it. The example requests market data and news.

```bash
python cookbook/24_observability/04_teams/langfuse_team.py
python cookbook/24_observability/04_teams/langfuse_team.py --async
```

Compare the synchronous and asynchronous runs. Look for market data and news spans under the financial analysis team.
