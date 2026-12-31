# Send spans with OpenInference

Choose one destination. Start a fresh process from the repository root and use test data. All examples call OpenAI and can incur charges. The destination can receive prompts, tool output and responses.

Install the Agno checkout, `openai`, `openinference-instrumentation-agno` and `opentelemetry-exporter-otlp-proto-http`. Set `OPENAI_API_KEY`.

## Trace an order lookup

The agent uses a local tool to find out when order A42 shipped. Look for two model spans around the tool span. Compare the synchronous and asynchronous examples.

- [LangSmith](langsmith_via_openinference.py) needs `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` and `LANGSMITH_ENDPOINT`. Use the API origin for your project, either `https://eu.api.smith.langchain.com` or `https://api.smith.langchain.com`.
- [Latitude](latitude_via_openinference.py) needs `LATITUDE_API_KEY` and `LATITUDE_PROJECT`.

```bash
python cookbook/24_observability/02_openinference/langsmith_via_openinference.py
python cookbook/24_observability/02_openinference/latitude_via_openinference.py
```

## Choose a Phoenix project

Install `arize-phoenix-otel` and `yfinance`. These examples look up public stock quotes. For the local example start Phoenix on port 6006. Use a shell without Phoenix cloud credentials or OTLP overrides. Look for the `agno-stock-price-agent` project.

```bash
python cookbook/24_observability/02_openinference/phoenix_local.py
```

For cloud projects set `PHOENIX_API_KEY` and `PHOENIX_COLLECTOR_ENDPOINT` to your key and organization URL. Start with one structured quote. The second script also needs `ddgs` for web search. Look for the quote under `default` and the news summary under `Testing-agno`.

```bash
python cookbook/24_observability/02_openinference/phoenix_cloud.py
python cookbook/24_observability/02_openinference/phoenix_projects.py
```

## Compare stock traces

Install `yfinance`. For Logfire set `LOGFIRE_WRITE_TOKEN` for an EU project. For Opik set `OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_EXPORTER_OTLP_HEADERS` for your project. Check for existing trace-specific settings before running it.

```bash
python cookbook/24_observability/02_openinference/logfire_via_openinference.py
python cookbook/24_observability/02_openinference/opik_via_openinference.py
```

Look for the two stocks in Logfire. In Opik filter by session `demo-session-001` and inspect the development metadata.
