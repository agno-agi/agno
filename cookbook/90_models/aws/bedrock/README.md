# Amazon Bedrock Converse

`AwsBedrock` uses the Bedrock Runtime client from boto3. The basic and search examples select a US Claude Haiku inference profile. Check [AWS credentials and region](../README.md) before running these commands from the repository root. Model calls can incur charges.

## Ask for a story

```bash
uv pip install agno boto3
python cookbook/90_models/aws/bedrock/basic.py
```

Run one mode at a time. Install `aioboto3` for async calls. Add `--stream` to print text as it arrives,
`--async` to use the async client or both to stream asynchronously.

## Search or request a typed response

[tool_use.py](tool_use.py) can send search queries to external services using `ddgs`.
Check the sources it cites. [structured_output.py](structured_output.py) validates a film idea and prints JSON.

```bash
uv pip install ddgs
python cookbook/90_models/aws/bedrock/tool_use.py --stream
python cookbook/90_models/aws/bedrock/structured_output.py
```

## Try a follow-up or a knowledge lookup

[db.py](db.py) saves two turns in a temporary SQLite database. Change the room in the first turn and check the answer to the second. The script removes its database when it exits.

```bash
uv pip install sqlalchemy
python cookbook/90_models/aws/bedrock/db.py
```

[knowledge.py](knowledge.py) indexes a short recipe in a temporary LanceDB directory. Set `OPENAI_API_KEY` for the OpenAI embedder. The recipe and question go to OpenAI for embedding and the retrieved text goes to Bedrock. Both services may charge for requests. Look for an eleven-minute simmer and lime zest added off the heat.

```bash
uv pip install lancedb openai
python cookbook/90_models/aws/bedrock/knowledge.py
```

## Supply your own async client

Install `aioboto3` alongside `boto3` so the installer can select compatible versions.
[async_client.py](async_client.py) opens a Bedrock Runtime client in `AWS_REGION`,
passes it to Amazon Nova Pro and closes it when the request finishes.

```bash
uv pip install boto3 aioboto3
python cookbook/90_models/aws/bedrock/async_client.py
```

For file input, [image_agent_bytes.py](image_agent_bytes.py) sends a sample receipt and
[pdf_agent_bytes.py](pdf_agent_bytes.py) sends a sample résumé to Bedrock. Review each file first.
