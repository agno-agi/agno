# models

Cookbook examples for this tools subsection.

| Example | Toolkit | What it shows |
|:--------|:--------|:--------------|
| `aimlapi_tools.py` | `AIMLAPITools` | Image, speech and transcription on AI/ML API through one agent; a second agent that makes a short video. Set `AIMLAPI_API_KEY`. |
| `azure_openai_tools.py` | `AzureOpenAITools` | Historical Azure DALL-E example. The supported deployments are retired. |
| `gemini_image_generation.py` | `GeminiTools` | Historical Imagen example. The default endpoint is retired. |
| [gemini_video_generation.py](gemini_video_generation.py) | `GeminiTools` | Video generation with Veo (Vertex AI). |
| [morph.py](morph.py) | `MorphTools` | Fast code edits with Morph. |
| `nebius_tools.py` | `NebiusTools` | Historical example. The hosted image service was discontinued. |
| [openai_tools.py](openai_tools.py) | `OpenAITools` | Transcribe a recording or generate an image. |

## Run from the repository root

### Review a Morph edit

Install `agno openai`. Run [morph.py](morph.py) without a flag to see the
sample. Set `OPENAI_API_KEY` and `MORPH_API_KEY` to send that sample to both
providers. Requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/91_tools/models/morph.py --apply
```

Look for type hints and `sum(values)` in the printed diff. Only the host
chooses the temporary file path. The script never runs the edited code.
The sample and Morph backup disappear when the temporary directory closes.

### Choose one OpenAI media tool

Install `agno openai`. Set `OPENAI_API_KEY`. Supply your own short speech recording in place of `recording.wav`. Only send recordings you have permission to share. Requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/91_tools/models/openai_tools.py --audio recording.wav
```

With `--audio recording.wav`, the toolkit sends the chosen file to OpenAI and prints the transcript. Replace those arguments with `--image` to create a bicycle illustration. Only one task runs. The image command prints a temporary PNG path. Remove the file when finished.

### Save a Vertex AI video with GeminiTools

Install `agno openai google-genai`. Set `OPENAI_API_KEY`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` and `VEO_MODEL_ID`. Configure Google Application Default Credentials. Use a Veo deployment in that region that returns video bytes and supports prompt enhancement. Requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/91_tools/models/gemini_video_generation.py
```

The OpenAI agent can only call `generate_video`. The toolkit submits the description to Vertex AI and polls until the operation finishes. This can take several minutes. Check for a new MP4 path in the temporary directory. Remove the clip when finished.
