# Gemini Interactions API

Run these examples from the repository root with a Google API key. The Interactions API can store conversations and run managed agents in remote environments. Requests and hosted tools can incur charges.

## Setup

```bash
python -m pip install -U agno google-genai
export GOOGLE_API_KEY=your-api-key
```

Use an up-to-date Google SDK. Preview agent availability varies by account. Leave `GOOGLE_GENAI_USE_VERTEXAI` unset.

## Examples

| File | Description |
|------|-------------|
| `basic.py` | Basic text generation (sync, async, streaming) |
| `tool_use.py` | Function calling with external tools |
| `multi_turn.py` | Multi-turn conversation with server-side history |
| `thinking.py` | Reasoning/thinking mode |
| `search.py` | Built-in Google Search tool |
| `image_understanding.py` | Image analysis from URLs, files, and bytes |
| `image_generation.py` | Generate images with response_modalities |
| `audio_understanding.py` | Audio analysis and transcription |
| `video_understanding.py` | Video analysis from URLs |
| `document_processing.py` | PDF document processing |
| `structured_output.py` | Structured JSON output with Pydantic schemas |

## Follow one conversation

Run [multi_turn.py](multi_turn.py) and check whether the second answer recalls Alice's hobby and the third suggests a suitable destination. Agno keeps the session in memory for this process. Google stores the interaction history. The three requests can incur charges.

```bash
python cookbook/90_models/google/gemini_interactions/multi_turn.py
```

## Usage

```python
from agno.agent import Agent
from agno.models.google import GeminiInteractions

agent = Agent(
    model=GeminiInteractions(id="gemini-3.5-flash"),
)
agent.print_response("Hello!")
```

### Image Understanding

```python
from agno.media import Image

agent.print_response(
    "What is in this image?",
    images=[Image(url="https://example.com/photo.jpg")],
)
```

### Structured Output

```python
from pydantic import BaseModel

class MovieReview(BaseModel):
    title: str
    rating: float

agent = Agent(
    model=GeminiInteractions(id="gemini-3.5-flash"),
    output_schema=MovieReview,
)
```

### Inference Tiers

```python
# Lower cost, higher latency
agent = Agent(
    model=GeminiInteractions(id="gemini-3.5-flash", service_tier="flex"),
)

# Lowest latency
agent = Agent(
    model=GeminiInteractions(id="gemini-3.5-flash", service_tier="priority"),
)
```

## Notes

- The Interactions API is experimental and may change in future versions
- Review your account’s retention settings before sharing any data.
- System instructions and tools must be re-sent each turn (they are interaction-scoped)
- For model requests, set `store=False` to disable server-side persistence. Agno requests server-side storage for both Antigravity and Deep Research.

## Run Antigravity

These examples use `antigravity-preview-09-2026` in the foreground. The hosted agent can access the network, run code and create remote files. Use only demo data and environments containing no secrets. Keep the connection open until the run completes. Files created there remain remote.

```shell
python cookbook/90_models/google/gemini_interactions/antigravity.py
python cookbook/90_models/google/gemini_interactions/antigravity_streaming.py
```

The first script requests a packing list and saves it remotely. The streaming example makes two independent requests to compare synchronous and asynchronous output from public web research.

The environment example provisions a remote workspace with the public Agno repository. It asks for folder names and prints the environment ID. Run the second command with that ID to reuse the same workspace before it expires. Use only a workspace from this demo.

```shell
python cookbook/90_models/google/gemini_interactions/antigravity_environment_config.py
python cookbook/90_models/google/gemini_interactions/antigravity_environment_config.py --environment-id YOUR_ENVIRONMENT_ID
```

The three-turn example uses a temporary SQLite session. It continues the interaction using history and reuses the remote environment to turn a CSV into two versions of a report. Check that the final total is 54. Change the attendance figures and run the script again to start fresh. Closing SQLite does not delete the hosted interaction.

```shell
python -m pip install sqlalchemy
python cookbook/90_models/google/gemini_interactions/antigravity_multi_turn.py
```

## Ground Deep Research in a brochure

Use `GOOGLE_API_KEY` with access to Deep Research and File Search. Uploading, indexing and research can incur charges. The script uploads the [fictional Alder brochure](../gemini/documents/product_brochure.md) to a new search store, enables Google Search and URL context, and asks Google to remove that store on exit. Gemini retains the background interaction. The local polling limit is ten minutes for research. The task may continue remotely after a timeout. Check your account before rerunning if a task times out or cleanup fails.

```shell
python cookbook/90_models/google/gemini_interactions/deep_research_file_search.py
```

Compare the cited finishes with the brochure and check the two manufacturer sources. Try asking about brightness controls instead.
