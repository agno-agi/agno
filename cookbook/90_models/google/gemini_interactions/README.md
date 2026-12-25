# Gemini Interactions API

Run these examples from the repository root with a Google API key. The Interactions API can store conversations and run managed agents in remote environments. Requests and hosted tools can incur charges.

## Setup

```bash
python -m pip install -U agno google-genai
export GOOGLE_API_KEY=your-api-key
```

Use an up-to-date Google SDK. Preview agent availability varies by account. Leave `GOOGLE_GENAI_USE_VERTEXAI` unset.

## Choose one question

```bash
python cookbook/90_models/google/gemini_interactions/basic.py --stream
```

[Basic](basic.py) sends one story prompt. Add `--async`, `--stream` or both to change the invocation. The [tool example](tool_use.py) accepts the same flags and uses `WebSearchTools` to look up news. Install `ddgs` for that example. Search queries can reach third parties and tool calls can trigger more model requests.

Compare [Google Search](search.py) with the external search function. For [thinking](thinking.py), check that the trip covers 270 miles in four hours. Both scripts accept `--async-stream` for a different question. [Structured output](structured_output.py) prints a validated film review as JSON.

## Send a public sample

The [image](image_understanding.py), [audio](audio_understanding.py), [video](video_understanding.py) and [paper](document_processing.py) examples fetch a public file and send it to Google. Check the source before substituting another URL. Only use material you can share.

[Image generation](image_generation.py) requests text and pictures from an image-capable preview model. It writes each returned image to a new `sunset-*` file in your current folder. Check the printed paths. Image generation can incur additional charges.

## Run Deep Research

Use an account with access to `deep-research-preview-04-2026`. Google stores the interactions and runs the work in the background. A task can continue and incur charges after the client stops. Check your account before retrying. Run one script at a time.

```bash
python cookbook/90_models/google/gemini_interactions/deep_research.py
```

- [Deep Research](deep_research.py) polls for a battery report. Use `--async-stream` for a vector database comparison.
- [Streaming](deep_research_streaming.py) streams a TPU report. Use `--async` to ask about inference engines instead.
- [Visualization](deep_research_visualization.py) requests semiconductor market charts and counts returned images. The charts are optional.
- [Multimodal research](deep_research_multimodal.py) sends a public wildlife image to Google. Use `--pdf` to send the linked research paper instead.
- [MCP](deep_research_mcp.py) needs `DEMO_MCP_URL`, a public HTTPS endpoint that you control. Provide only a read-only `get_status` tool over fictional deployments. Google receives the URL and can contact the server. Keep credentials and private data out of both.

For the next two examples, install `sqlalchemy`. Each invocation starts a fresh temporary SQLite session. Closing it does not remove Google's copy.

- [Collaborative planning](deep_research_collaborative_planning.py) requests and refines a TPU research plan. Review both responses. Press Enter to stop or type `y` to execute the revised plan in a third request.
- [Multi-turn research](deep_research_multi_turn.py) makes three linked requests. Check whether the final forecast refers to the battery technologies from the earlier report.

## Follow one conversation

Run [multi_turn.py](multi_turn.py) and check whether the second answer recalls Alice's hobby and the third suggests a suitable destination. Agno keeps the session in memory for this process. Google stores the interaction history. The three requests can incur charges.

```bash
python cookbook/90_models/google/gemini_interactions/multi_turn.py
```

## Inference tiers

When supported, set `service_tier="flex"` or `service_tier="priority"` on the model in [basic.py](basic.py). Check your account's supported tiers and pricing.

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
