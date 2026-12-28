# Ollama

Install `ollama` in the demo environment and start a local Ollama server on port 11434. Clear `OLLAMA_API_KEY` in both terminals. The scripts set the local host explicitly. Download `qwq:32b` and `deepseek-r1:8b` with `ollama pull` for the comparison. These are large downloads. The separate reasoning example uses `llama3.2:latest` and `deepseek-r1:14b`.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/ollama/local_reasoning.py
```

Check both answers against 1081. Repeat after the models load to see how startup affects timing. In the two-stage example Agno can fall back to the first model's answer text.

Try the [two-stage dilemma](reasoning_model_deepseek.py) with both local models available. Check which assumptions the answer makes about each option.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/ollama/reasoning_model_deepseek.py
```

## Examples

- [local_reasoning.py](local_reasoning.py) — Time two local Ollama models on the same problem.
- [reasoning_model_deepseek.py](reasoning_model_deepseek.py) — Pair two local models to compare ethical arguments.
