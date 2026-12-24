# DashScope

Set `DASHSCOPE_API_KEY` for the Singapore endpoint and check that the [Model Studio console](https://modelstudio.console.alibabacloud.com/) lists the model you want to run. For another service region, set `base_url` on `DashScope` to the endpoint that matches your key. Text examples use `qwen-plus`. Image examples send the public photo URL, a JPEG you choose, or the bundled receipt. Use only files you can share.

Activate a Python environment at the repository root. Hosted requests can incur charges. Install the client and any extra packages listed for your example.

```bash
uv pip install -e libs/agno openai
python cookbook/90_models/dashscope/basic.py
```

`basic.py` and `tool_use.py` stream one reply by default. Add `--async` to use the asynchronous client, `--no-stream` to wait for the full response, or both. Web search uses DDGS from your application and can require a second model call.

## Examples

| Command | Extra packages | What to try |
| --- | --- | --- |
| `python cookbook/90_models/dashscope/basic.py` | — | Write a two-sentence ghost story at a train station. Add `--thinking` to set a 5,000-token thinking budget while streaming. |
| `python cookbook/90_models/dashscope/tool_use.py` | `ddgs` | Find a recent AI model release and check the date against the original announcement. |
| `python cookbook/90_models/dashscope/structured_output.py` | — | Generate a mystery set in New York and print the validated movie pitch. Check the characters and ending. The model uses JSON mode and Agno validates the fields locally. |
| `python cookbook/90_models/dashscope/image_agent.py` | `ddgs` | Send a bridge URL to `qwen3-vl-plus`. Compare the visual clues and check the source it found online. Add `--jpeg path/to/landmark.jpg` for your own photo or `--async` for the async client. |
| `python cookbook/90_models/dashscope/image_agent_bytes.py` | — | Read the bundled receipt as bytes with `qwen-vl-plus`. Check the items and total against the receipt. |
| `python cookbook/90_models/dashscope/thinking_agent.py` | — | Ask `qvq-max` to reconcile the line items with the total on the bundled receipt. Look for taxes or other charges. |
| `python cookbook/90_models/dashscope/knowledge_tools.py` | `lancedb tantivy` | Set `OPENAI_API_KEY` for embeddings. Search two notes in a temporary hybrid index. Look for Birch Studio and a portable projector, then try a group of 15. |
| `python cookbook/90_models/dashscope/retry.py MODEL_ID` | — | Replace `MODEL_ID` with a model available to your account. Add `--no-retries` to turn off Agno retries. SDK retry settings can still apply. |
