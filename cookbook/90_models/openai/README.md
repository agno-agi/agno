# OpenAI

Start with [one text prompt](responses/basic.py). Install `openai` and set `OPENAI_API_KEY`. These examples send data to providers and can incur charges. Confirm that your project has access to the selected model.

Run from the repository root after [setting up the demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/90_models/openai/responses/basic.py --stream
```

Watch the two-sentence mystery appear, then change the prompt or remove `--stream`. Add `--async` to try the asynchronous API.

## Choose an example

- [Agents](agents/) covers a movie pitch, museum search, memory, PDF questions and image attachments.
- [Responses](responses/) covers the API options, service tiers, retries, tools and conversation storage.
- [Audio](audio/) covers recorded speech, spoken replies and streaming transcripts.
- [Decisions](decisions/) classifies a support ticket and shows the probabilities behind each answer.

For a different provider with an OpenAI-compatible endpoint, see [compatible protocols and role mapping](../openai_like/).
