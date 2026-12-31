# GPT-OSS on Hugging Face

Set `HF_TOKEN` to a [Hugging Face token](https://huggingface.co/settings/tokens) with permission to make calls to Inference Providers. Check access to a provider serving `openai/gpt-oss-120b`. Hosted model requests can incur charges. Run from the Agno repository root in an active virtual environment.

## Ask for two books

[Basic](basic.py) sends one prompt. Look for two recommendations and one reason for each.

```sh
uv pip install -U agno huggingface_hub
python cookbook/90_models/huggingface/basic.py --async --stream
```

Run with no flags to wait for the full answer synchronously. Use `--stream` to print the answer as it arrives, `--async` to switch clients or both to stream asynchronously.

## Write an essay

[Essay writer](llama_essay_writer.py) uses GPT-OSS despite the historical filename. Compare the 300-word instruction with the separate 4,096-token limit. Change the topic or target length.

```sh
python cookbook/90_models/huggingface/llama_essay_writer.py
```

## Search for AI news

[Search](tool_use.py) needs a provider with tool calling. Public search services receive the query. Returning the search result to the model can incur another charge. Check the date and URL against the cited article. Add `--stream` to see the reply as it arrives.

```sh
uv pip install ddgs
python cookbook/90_models/huggingface/tool_use.py
```

## Try retries

[Retry](retry.py) accepts a hosted model ID. Agno can make up to three more attempts after a retryable error. Add `--no-retries` to disable Agno retries.

```sh
python cookbook/90_models/huggingface/retry.py openai/gpt-oss-120b
```
