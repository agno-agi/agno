# models

Cookbook examples for this tools subsection.

| Example | Toolkit | What it shows |
|:--------|:--------|:--------------|
| `aimlapi_tools.py` | `AIMLAPITools` | Image, speech and transcription on AI/ML API through one agent; a second agent that makes a short video. Set `AIMLAPI_API_KEY`. |
| `azure_openai_tools.py` | `AzureOpenAITools` | Image generation on Azure OpenAI. |
| `gemini_image_generation.py` | `GeminiTools` | Image generation with Imagen. |
| `gemini_video_generation.py` | `GeminiTools` | Video generation with Veo (Vertex AI). |
| `morph.py` | `MorphTools` | Fast code edits with Morph. |
| `nebius_tools.py` | `NebiusTools` | Image generation on Nebius Token Factory. |
| [openai_tools.py](openai_tools.py) | `OpenAITools` | Transcribe a recording or generate an image. |

## Run from the repository root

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
