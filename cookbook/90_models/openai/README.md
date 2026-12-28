# OpenAI

Start with [one text prompt](responses/basic.py). Install `openai` and set `OPENAI_API_KEY`. These examples send data to providers and can incur charges. Confirm that your project has access to the selected model.

Run from the repository root after [setting up the demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/90_models/openai/responses/basic.py --stream
```

Watch the two-sentence mystery appear, then change the prompt or remove `--stream`. Add `--async` to try the asynchronous API.

- [Chat examples](chat/) include Responses, audio through Chat Completions and an OpenAI-compatible endpoint. Check the model in each script when choosing an API.
- [Responses examples](responses/) cover conversation state, structured data, image and PDF inputs, search and other tools.
- [Decisions](decisions/) turns a support ticket into a set of typed answers with probabilities.
