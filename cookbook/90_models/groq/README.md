# Groq Cookbook

Run from the Agno repository root in an activated environment. Set `GROQ_API_KEY` for an account with access to the model you choose. Model requests and hosted tools can incur charges.

## Ask for one story

```bash
uv pip install -e libs/agno groq
python cookbook/90_models/groq/basic.py
```

Add `--stream` to print the answer as it arrives or `--async` to use the async client. Combine the flags to stream asynchronously. Each invocation asks for one story.

## Compare articles with a search tool

[Web search and article extraction](tool_use.py) sends queries to a search provider and requests to article websites. Newspaper creates a cache in the system temporary directory. Inspect the links in the answer. Add `--async` to use asynchronous streaming.

```bash
uv pip install ddgs newspaper4k lxml_html_clean
python cookbook/90_models/groq/tool_use.py
```

## Research with a search provider

The research examples use Groq and a search provider. Both can incur charges. Each script asks for two city searches, limits the agent to two tool calls and leaves a report in a new temporary directory. Open the printed path and check the sources. Exa restricts results to the past 90 days. Seltz defaults to five results per query. Try the same topic in your city.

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

## Validate a movie pitch in JSON mode

```shell
python cookbook/90_models/groq/structured_output.py
```

## Recall a follow-up from chat history

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/groq/db.py
```

## Retrieve a recipe

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/groq/knowledge.py
```

## Read a receipt

The script sends a bundled receipt to Groq. Compare the prices with the original.

```shell
python cookbook/90_models/groq/image_agent.py
```

## Search across three notes

[Deep knowledge](deep_knowledge.py) asks Groq to search separate notes about indexing, embeddings and retrieval, using a temporary LanceDB hybrid index. It prints the search terms before the answer. Check the citations against the three notes in the script. Try changing the wording of one note.

Set `GROQ_API_KEY` and `OPENAI_API_KEY`. OpenAI receives the notes and queries for embedding. Groq receives the question, retrieved notes and any saved history. Both providers may charge for the requests. The agent can call the search tool up to four times per run.

```shell
uv pip install agno groq openai lancedb sqlalchemy
python cookbook/90_models/groq/deep_knowledge.py
```

The default discards local history on exit. To try a follow-up, use a dedicated SQLite file you control. The prompts and answers remain in that file. The temporary search index is rebuilt on each run.

```shell
python cookbook/90_models/groq/deep_knowledge.py --session-file demo-notes.db
python cookbook/90_models/groq/deep_knowledge.py --session-file demo-notes.db "Which of those steps uses keywords?"
```

## Compare search, teamwork and reasoning

Set `GROQ_API_KEY` for an account with access to the models in these examples. Model calls and hosted tools can incur charges.

```shell
uv pip install ddgs yfinance
python cookbook/90_models/groq/browser_search.py
python cookbook/90_models/groq/agent_team.py
python cookbook/90_models/groq/reasoning_agent.py
```

- Groq hosts the browser search. Compare the answer with the date and link on the park website.
- The team delegates a news lookup to one member and a Yahoo Finance quote to another. Check the source date and ticker. Quotes may be delayed.
- The reasoning example uses two GPT-OSS calls. The second receives the first stage’s text to compare 9.11 and 9.90. See the [Qwen and finance examples](reasoning/README.md) for other tasks.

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

## Limit retries

The [retry example](retry.py) asks for a workshop title. It disables SDK retries and lets Agno retry temporary errors after one, two and four seconds. Add `--no-retries` to allow a single attempt.

```bash
python cookbook/90_models/groq/retry.py openai/gpt-oss-120b
```
