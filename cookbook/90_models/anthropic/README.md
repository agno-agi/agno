# Anthropic Claude

Activate your Python environment, set `ANTHROPIC_API_KEY` and run these commands
from the repository root. Each model request can incur charges. For AWS credentials,
use [Claude on Bedrock](../aws/claude/).

## Ask for a story

```bash
uv pip install agno anthropic
python cookbook/90_models/anthropic/basic.py
```

The default prints the finished answer. Add `--stream` to see the response as
it arrives or `--async` to use the async client. Combine both flags for async
streaming. Each invocation runs one mode.

## Thinking and tools

Compare [adaptive thinking](adaptive_thinking.py) on Sonnet 4.6 with a [fixed budget](thinking.py) on Sonnet 4.5. Each script sends one request. Add `--stream` to see the answer arrive.

[Trailing user turns](append_trailing_user_message.py) uses Opus 4.7 for reasoning and Sonnet 4.6 for the answer. Expect two requests. Compare the printed continuation with the one produced by `--custom`.

[Order preview](pydantic_tool_input.py) passes nested Pydantic objects into a local tool. Run it with `--delivery` to try a sample address or omit that flag for pickup. Both orders should total 825 cents. Add `--async` for the async client. The function places no orders.

[Server tools](server_tools_multi_turn.py) makes three linked requests using in-memory history. The model can search the web, fetch pages and execute Python on Anthropic’s servers. Use only public sample data. Check tool access and costs first.

## Search the web

This agent uses `ddgs` to search external sites for recent news. Check the
sources in the answer. The same two flags work here.

```bash
uv pip install ddgs
python cookbook/90_models/anthropic/tool_use.py --stream
```

## Validate a structured answer

The first script validates a film idea and prints JSON. The second prints a
travel plan through the streaming interface. Agno waits for the complete
response before validating and displaying it.

```bash
python cookbook/90_models/anthropic/structured_output.py
python cookbook/90_models/anthropic/structured_output_stream.py
```

## Ask a second model to check an explanation

In [advisor.py](advisor.py), Sonnet can consult Opus before explaining how Yosemite’s granite formed. Check that your project has access to both models and the advisor beta. An advisor call can incur additional charges.

```bash
python cookbook/90_models/anthropic/advisor.py
```

Look for the sequence from cooling underground to exposure at the surface. The text alone does not establish whether Sonnet used the advisor.

## Try a beta or a hosted skill

[betas.py](betas.py) pairs the context editing header with a configuration and
a local temperature lookup. Compare it with [context_management.py](context_management.py)
to inspect edits Claude actually reports. For generated files, see the
[Claude Skills examples](skills/).

```bash
python cookbook/90_models/anthropic/betas.py
```

## Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/anthropic/db.py
```

## Run Agent that uses knowledge

Set `AZURE_EMBEDDER_OPENAI_API_KEY`, `AZURE_EMBEDDER_OPENAI_ENDPOINT` and `AZURE_EMBEDDER_DEPLOYMENT` for an Azure OpenAI deployment of `text-embedding-3-small`. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/anthropic/knowledge.py
```

## Run Agent that uses memory

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
uv pip install sqlalchemy
python cookbook/90_models/anthropic/memory.py
```

## Read an image

The URL example asks Claude for two clues to the identity of a bridge. Compare that with [the local receipt examples](../README.md#compare-local-files-and-uploads). Each request sends the image to Anthropic and can incur charges.

```shell
python cookbook/90_models/anthropic/image_input_url.py
```

## Run Agent with Thinking enabled

```shell
python cookbook/90_models/anthropic/thinking.py
```

## Use interleaved thinking

Install `yfinance` for the market data tool.

Claude uses a calculator and two Yahoo Finance quotes to work through a hypothetical portfolio. Quotes can be delayed. If both prices rise by 15%, a $50,000 portfolio should be worth $57,500 before fees. Try a different percentage.

```shell
python cookbook/90_models/anthropic/financial_analyst_thinking.py
```

## Adaptive Thinking with `output_config`

For Claude 4.6 models that support adaptive thinking, use `output_config` to control thinking depth via the `effort` parameter. Keep `thinking` and `output_config` as separate top-level parameters:

```shell
python cookbook/90_models/anthropic/adaptive_thinking.py
```

```python
from agno.models.anthropic import Claude

model = Claude(
    id="claude-sonnet-4-6",
    max_tokens=4096,
    thinking={"type": "adaptive"},
    output_config={"effort": "high"},
)
```

**Valid effort values:**
- `"low"` - Most efficient, significant token savings
- `"medium"` - Balanced approach with moderate savings
- `"high"` - Default, high capability for complex reasoning
- `"max"` - Absolute maximum capability (Opus 4.6 only)

## Set a timeout or require a typed result

Use `ANTHROPIC_API_KEY` for these examples. Model calls and hosted tool use can incur charges. Run commands from the repository root.

```shell
python cookbook/90_models/anthropic/basic_with_timeout.py
python cookbook/90_models/anthropic/structured_output_strict_tools.py
```

- The timeout example disables SDK retries and sets a 15-second network timeout. Add `--timeout 1` to try a shorter value. A timeout can interrupt the request.
- The weather example validates both the tool arguments and the answer. The local tool returns fixed sample data. Ask for Fahrenheit and compare the JSON.

## Read attachments

These requests send the selected content to Anthropic. The image example above downloads the picture before sending it. Claude can fetch the PDF from its public URL. The other examples read [travel receipts](../../99_docs/sdk/setup/data/receipts.csv) and [a workshop itinerary](../../99_docs/sdk/setup/data/itinerary.md) from this checkout.

```shell
python cookbook/90_models/anthropic/csv_input.py
python cookbook/90_models/anthropic/markdown_input.py
python cookbook/90_models/anthropic/pdf_input_url.py
```

Look for £54 in total, including £42 for the train. The workshop starts with a station meeting at 09:00 on Friday, 8 hours and 10 minutes before the return train. Check the quantities in the PDF against the selected recipe.

## Manage context and compare cache usage

The first script asks Claude to clear earlier studio lookups while keeping one recent result. Birch has 18 seats. Look for three spare seats and compare the reported context edits. Claude can batch lookups or report no edits.

```shell
python cookbook/90_models/anthropic/context_management.py
```

Each cache example sends this checkout’s cookbook README and style guide to Claude twice. Check your local changes before sharing them. Compare the printed cache write and read token counts. An eligible prefix can be reused, but zero counts are possible. Cache writes and reads have separate pricing.

```shell
python cookbook/90_models/anthropic/prompt_caching.py
python cookbook/90_models/anthropic/prompt_caching_extended.py
python cookbook/90_models/anthropic/prompt_caching_multi_block.py
python cookbook/90_models/anthropic/prompt_caching_with_dynamic_block.py
```

- Compare the default cache duration with an explicit one-hour request.
- The multi-block example sets separate breakpoints for tools and system text. Set `cache_tools = False` to try one-hour system blocks without a separate tool breakpoint. A one-hour breakpoint must come before any five-minute breakpoint.
- The dynamic example adds an uncached UTC timestamp after the stable guide. Compare the times in the two answers.

## Run hosted tools

Anthropic hosts these tools. Check that your account supports them. The MCP example lets Anthropic contact the public DeepWiki server about the Agno repository.

```shell
python cookbook/90_models/anthropic/code_execution.py
python cookbook/90_models/anthropic/mcp_connector.py
python cookbook/90_models/anthropic/web_fetch.py
python cookbook/90_models/anthropic/web_search.py
```

- Ask for the population standard deviation of the numbers 1 through 10. It rounds to 2.872. The mean is 5.5.
- Check the file link returned by DeepWiki. Keep the MCP server name and toolset name in sync.
- Compare fetching one specified Wikipedia page with searching python.org for release notes. The search script prints the reported search count when available.

## Limit retries

The [retry example](retry.py) asks for a workshop title. It disables SDK retries and lets Agno retry temporary errors after one, two and four seconds. Add `--no-retries` to allow a single attempt.

```bash
python cookbook/90_models/anthropic/retry.py claude-sonnet-4-6
```
