# Google Gemini

Start with a [two-sentence story](gemini/basic.py). Set `GOOGLE_API_KEY` in your shell and leave `GOOGLE_GENAI_USE_VERTEXAI` unset for the Gemini Developer API. From the repository root, run these commands in your active Python environment. Hosted requests can incur charges.

```bash
uv pip install agno google-genai
python cookbook/90_models/google/gemini/basic.py --stream
```

Watch the story appear as Gemini writes it. Add `--async` to stream from the asynchronous client, or change the setting in the prompt.

## Choose an example

- [Gemini](gemini/) covers individual model features, including grounding, reasoning budgets and file search.
- [Build agents with Gemini](gemini_3/) starts with a Paris itinerary and ends with a local AgentOS server. Each example also runs independently.
- [Decisions](gemini_decisions/) asks for probabilities on typed questions.
- [Interactions](gemini_interactions/) covers stored conversations, hosted tools and remote agents. Check the guide before sending data or starting a research job.
