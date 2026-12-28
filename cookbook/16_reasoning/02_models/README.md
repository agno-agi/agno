# Reasoning models

For a first comparison, install `google-genai` in the [demo environment](../README.md) and set `GOOGLE_API_KEY`. This example sends the question to Gemini three times and can incur charges.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/gemini/basic_reasoning.py
```

Verify that 9.9 equals 9.90 and exceeds 9.11. Change the decimals and check both answers. The second agent uses an extra model pass. A completed final answer alone cannot confirm that pass succeeded.

## Check a streamed answer

The event examples print the number of reasoning characters when a run completes.
Zero means no reasoning text was returned. A partial answer with no completion
event raises an error. Neither value tells you how many tokens were billed.

## Choose a provider

- [Claude](anthropic/) — Compare one Claude call with an extra pass using extended thinking.
- [Azure OpenAI](azure_openai/) — Stream async events from GPT-4.1 on Azure and check for reasoning content.
- [DeepSeek](deepseek/) — Build a road trip around driving and rest constraints.
- [Gemini](gemini/) — Compare a single Gemini call with a separate high-thinking pass.
- [Groq](groq/) — Time a direct Groq request and a two-provider request.
- [Ollama](ollama/) — Time two local Ollama models on the same problem.
- [OpenAI](openai/) — Stream a GPT-6 Astra solution to the bridge puzzle.
- [Vertex AI](vertex_ai/) — Stream async events from Gemini on Vertex AI and check for reasoning content.
- [xAI](xai/) — Set high reasoning effort on Grok for a market comparison.

See the [Foundry archive](azure_ai_foundry/) for the former DeepSeek-R1 examples.
