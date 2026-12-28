# Mistral Cookbook

Run from the Agno repository root in an activated environment. Set `MISTRAL_API_KEY` for an account with access to the model you choose. Model requests and hosted tools can incur charges.

## Ask for one story

```bash
uv pip install -e libs/agno "mistralai>=2.0.0" "httpx2!=2.16.1"
python cookbook/90_models/mistral/basic.py
```

Add `--stream` to print the answer as it arrives or `--async` to use the async client. Combine the flags to stream asynchronously. Each invocation asks for one story. The default is Mistral Small. Use `--model mistral-large-latest` to try Mistral Large.

## Choose a tool

[Custom forecasts](tool_use.py) uses local sample data for Paris and Tokyo. Change the cities or try `--async`. [Async web search](async_tool_use.py) streams the result of a query to a web search service. Check the date and link. Add `--model mistral-small-latest` to compare the same search with Mistral Small.

```bash
python cookbook/90_models/mistral/tool_use.py
uv pip install ddgs
python cookbook/90_models/mistral/async_tool_use.py
```

## Get a typed movie pitch

The [structured output example](structured_output.py) uses web search to find a landmark. Look for it in the setting field. The default uses Mistral Large. Try `--async --model mistral-small-latest` for an asynchronous request with Mistral Small.

```bash
uv pip install ddgs
python cookbook/90_models/mistral/structured_output.py
```

## Read a local receipt

These examples send a bundled JPEG to Ministral 14B. Compare the result with the receipt. [Send raw bytes](image_bytes_input_agent.py), [transcribe the document](image_transcribe_document_agent.py) or [extract a typed receipt](image_ocr_with_structured_output.py).

```bash
python cookbook/90_models/mistral/image_file_input_agent.py
```

## Remember preferences across sessions

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
uv pip install sqlalchemy
python cookbook/90_models/mistral/memory.py
```

## Check sources and validate a profile

Both examples send queries to a web search service. Model requests may incur charges. Check the dates in the Mistral Small news summary. The second example validates a name and description with Pydantic. Verify the facts against the company website.

```shell
uv pip install ddgs
python cookbook/90_models/mistral/mistral_small.py
python cookbook/90_models/mistral/structured_output_with_tool_use.py
```

## Compare workflow diagrams

Run from the repository root. The example sends two PNGs from `cookbook/04_workflows/assets` to Ministral 14B. Compare the answer with the arrows in each diagram.

```shell
python cookbook/90_models/mistral/image_compare_agent.py
```
