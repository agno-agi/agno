# GPT-OSS on Hugging Face

Set `HF_TOKEN` to a token with inference-provider permission and access to a provider serving `openai/gpt-oss-120b`. Requests can incur charges. Run from the repository root in an activated environment.

```shell
uv pip install agno huggingface_hub
```

## Compare four response modes

Send the same book question four times. Compare when text first appears with and without streaming, then check the two async calls.

```shell
python cookbook/90_models/huggingface/basic.py
```

## Write a short essay

The historical filename mentions Llama. The example uses GPT-OSS. Change the 300-word instruction and compare the result with the separate 4,096-token generation limit.

```shell
python cookbook/90_models/huggingface/llama_essay_writer.py
```
