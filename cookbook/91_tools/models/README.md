# models

Choose one operation or inspect how an older integration registers its tools.

| Example | Toolkit | What it shows |
|:--------|:--------|:--------------|
| [aimlapi_tools.py](aimlapi_tools.py) | `AIMLAPITools` | Choose one image, speech, video or transcription task. |
| [azure_openai_tools.py](azure_openai_tools.py) | `AzureOpenAITools` | Inspect a sample deployment URL offline. |
| [gemini_image_generation.py](gemini_image_generation.py) | `GeminiTools` | Inspect the legacy Imagen setting with video disabled. |
| [gemini_video_generation.py](gemini_video_generation.py) | `GeminiTools` | Video generation with Veo (Vertex AI). |
| [morph.py](morph.py) | `MorphTools` | Fast code edits with Morph. |
| [nebius_tools.py](nebius_tools.py) | `NebiusTools` | Compare registered tools with and without the image tool. |
| [openai_tools.py](openai_tools.py) | `OpenAITools` | Transcribe a recording or generate an image. |

## Run from the repository root

### Inspect legacy image tools offline

The original Azure DALL-E deployments, Nebius image service and Gemini API Imagen endpoint have been retired. These scripts print configuration without calling those endpoints. They use placeholder keys. Install `agno requests openai google-genai` and leave `GOOGLE_GENAI_USE_VERTEXAI` unset.

```bash
python cookbook/91_tools/models/azure_openai_tools.py
python cookbook/91_tools/models/nebius_tools.py
python cookbook/91_tools/models/nebius_tools.py --disable
python cookbook/91_tools/models/gemini_image_generation.py
```

Look for `illustrations` in the Azure URL. Compare the two Nebius tool lists. Gemini should list only `generate_image`. A registered tool does not guarantee that the provider still accepts its requests.

### Choose one AI/ML API operation

Install `agno openai` and set `AIMLAPI_API_KEY`. Each command sends a request to AI/ML API and can incur charges. Pick one. For transcription, substitute a short local recording you have permission to share.

```bash
python cookbook/91_tools/models/aimlapi_tools.py --image
python cookbook/91_tools/models/aimlapi_tools.py --speech
python cookbook/91_tools/models/aimlapi_tools.py --video
python cookbook/91_tools/models/aimlapi_tools.py --transcribe recording.mp3
```

Generation gives the agent only the selected tool, then prints the path of a new temporary file. Remove it when finished. Video can take several minutes. Transcription sends the selected file directly to the provider and prints the transcript.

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
