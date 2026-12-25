# Claude on Amazon Bedrock

`Claude` from `agno.models.aws` uses the Anthropic Bedrock client. The basic and search examples select a global Claude Sonnet inference profile. Check [AWS credentials and region](../README.md) before running these commands from the repository root. Model calls can incur charges.

## Ask for a story

```bash
uv pip install agno 'anthropic[bedrock]' boto3
python cookbook/90_models/aws/claude/basic.py
```

Run one mode at a time. Add `--stream` to print text as it arrives,
`--async` to use the async client or both to stream asynchronously.

## Search or request a typed response

[tool_use.py](tool_use.py) can send search queries to external services using `ddgs`.
Check the sources it cites. [structured_output.py](structured_output.py) validates a film idea and prints JSON.

```bash
uv pip install ddgs
python cookbook/90_models/aws/claude/tool_use.py --stream
python cookbook/90_models/aws/claude/structured_output.py
```

## Try a follow-up or a knowledge lookup

[db.py](db.py) saves two turns in a temporary SQLite database. Change the room in the first turn and check the answer to the second. The script removes its database when it exits.

```bash
uv pip install sqlalchemy
python cookbook/90_models/aws/claude/db.py
```

[knowledge.py](knowledge.py) indexes a short recipe in a temporary LanceDB directory. Set `OPENAI_API_KEY` for the OpenAI embedder. The recipe and question go to OpenAI for embedding and the retrieved text goes to Bedrock. Both services may charge for requests. Look for an eleven-minute simmer and lime zest added off the heat.

```bash
uv pip install lancedb openai
python cookbook/90_models/aws/claude/knowledge.py
```

## Continue a conversation

[Trailing user turns](append_trailing_user_message.py) supplies a conversation that ends with an assistant answer. Run it with and without `--custom` to compare the appended text. The example and [adaptive thinking](adaptive_thinking.py) use the US Sonnet 4.6 inference profile. Pick a supported source region. Pass `--stream` to the thinking example for an incremental response.

```bash
python cookbook/90_models/aws/claude/append_trailing_user_message.py --custom
```

## Other Claude features

To try adaptive thinking, see [adaptive_thinking.py](adaptive_thinking.py).
Check the model ID, region and supported effort levels for your account before running.
[image_agent.py](image_agent.py) sends a sample receipt to Bedrock. Review the file first.
