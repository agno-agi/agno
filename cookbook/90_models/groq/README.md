# Groq Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `GROQ_API_KEY`

```shell
export GROQ_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U groq ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/groq/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/groq/tool_use.py
```

The research examples send queries to Groq and a search provider. Both can incur charges. Each script saves a report in a new temporary directory and prints its path. Compare the sources or change the topic to your city.

For Exa, set `EXA_API_KEY`.

```shell
uv pip install exa-py
python cookbook/90_models/groq/research_agent_exa.py
```

For Seltz, set `SELTZ_API_KEY`.

```shell
uv pip install seltz
python cookbook/90_models/groq/research_agent_seltz.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/groq/structured_output.py
```

### 7. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/groq/db.py
```

### 8. Run Agent that uses knowledge

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/groq/knowledge.py
```

### 9. Run Agent that analyzes an image

```shell
python cookbook/90_models/groq/image_agent.py
```

## Inspect tool call metrics

Model requests can incur charges. A local tool returns 14 available seats. Compare the token counts for the tool request and the answer with the run total. Change the booking size and rerun.

```shell
python cookbook/90_models/groq/metrics.py
```

## Transcribe or translate a recording

Set `GROQ_API_KEY` and `OPENAI_API_KEY`. Both providers can incur charges. OpenAI selects the tool. The tool uses the recording selected in the script and prints Groq's answer directly.

Transcribe the public conversation in its original language. Groq reads the sample URL.

```shell
uv pip install openai groq agno
python cookbook/90_models/groq/transcription_agent.py
```

To translate a recording to English, replace the sample path with a non-English recording you can share with Groq. The script uploads that file to Groq and prints the English text.

```shell
python cookbook/90_models/groq/translation_agent.py path/to/recording.mp3
```

Try a second recording and compare the English translations.
