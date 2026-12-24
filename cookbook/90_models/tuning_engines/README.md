# Tuning Engines Cookbook

Send a prompt through the model alias enabled for your team.

## 1. Create an inference key

Choose an [inference key](https://app.tuningengines.com/docs/inference-api) authorized for the model alias and role you want to use. Keep management credentials separate.

## 2. Export environment variables

```shell
export TUNING_ENGINES_API_KEY="your-inference-key"
export TUNING_ENGINES_MODEL="your-enabled-alias"
```

For a custom deployment, configure your trusted inference endpoint.

```shell
export TUNING_ENGINES_BASE_URL=https://your-host.example.com/v1
```

## 3. Install libraries

```shell
uv pip install -U agno openai
```

## 4. Run the example

This request can incur charges. Look for suggestions to investigate a usage spike. Try a different enabled model alias and compare the responses.

```shell
python cookbook/90_models/tuning_engines/basic.py
```

Compare the requested checks for request volume and prompt length. The script asks for an investigation plan using a hypothetical incident. It does not retrieve your tenant’s traces.
