# SambaNova

Set `SAMBANOVA_API_KEY` and confirm your account can use `Meta-Llama-3.3-70B-Instruct`. Each invocation sends one model request and can incur charges.

```sh
uv pip install agno openai
python cookbook/90_models/sambanova/basic.py
```

The default streams a two-sentence mystery. Add `--buffered` to wait for the full reply. Add `--async` to use the asynchronous client. Combine both options to see how a buffered async call behaves.

```sh
python cookbook/90_models/sambanova/basic.py --async --buffered
```

For a retry example, see [retry.py](retry.py). Check [SambaNova’s compatibility notes](https://community.sambanova.ai/t/open-ai-compatibility/195) before adding request options for another provider.
