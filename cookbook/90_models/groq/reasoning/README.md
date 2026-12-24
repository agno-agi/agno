# Groq reasoning

Set `GROQ_API_KEY` for the model. Requests may incur charges. Install the Python packages and run the examples from the repository root.

```shell
uv pip install agno groq openai lancedb
```

See [the Groq guide](../README.md) for other examples.

## Recipe search with Qwen

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
python cookbook/90_models/groq/reasoning/demo_qwen_2_5_32B.py
```
