# Build agents with Gemini

Start with one streaming response, add tools and memory, then serve the agents together with AgentOS. Each file also runs on its own. For standalone model settings, see the [Gemini provider examples](../gemini/README.md).

## Setup

From the repository root, activate a Python 3.12 environment, install the [requirements](requirements.txt) and set `GOOGLE_API_KEY`. Use the Gemini Developer API and leave `GOOGLE_GENAI_USE_VERTEXAI` unset. Check that your account can access each model you want to try.

```shell
uv pip install -r cookbook/90_models/google/gemini_3/requirements.txt
```

These examples send prompts and selected files to Google. Model, search, embedding, storage and cache requests can incur charges. Tool calls, teams and workflows can make several requests. Use recordings, documents and images you can share. Run only the command you want to try.

## Start with text

```shell
python cookbook/90_models/google/gemini_3/city_itinerary.py
```

Change Paris to a city you know. The itinerary streams as Gemini answers. Run the other examples with the same command and the filename in the table.

| Lesson | What to inspect |
| --- | --- |
| [city_itinerary.py](city_itinerary.py) | An asynchronous call streams the itinerary. |
| [annual_reports.py](annual_reports.py) | The agent can call a web search tool to find annual reports. Check the dates and links. |
| [movie_review.py](movie_review.py) | The movie review has a rating in the range 0–10 and separate pros and cons. |
| [google_search.py](google_search.py) | Gemini uses Google Search directly. Check the two NASA announcements against their sources. |
| [Grounding](../gemini/grounding.py) | Follow the provider example to inspect citations. |
| [url_context.py](url_context.py) | Compare two documentation pages by URL. |
| [thinking_level.py](thinking_level.py) | Compare `--level low` with the default high setting. Two trips should carry all five packages. For a numeric budget see the [Gemini 2.5 example](../gemini/agent_with_thinking_budget.py). |

## Work with media and files

```shell
python cookbook/90_models/google/gemini_3/image_input.py path/to/landmark.jpg
python cookbook/90_models/google/gemini_3/image_generation.py
python cookbook/90_models/google/gemini_3/audio_input.py
python cookbook/90_models/google/gemini_3/text_to_speech.py --voice Kore
python cookbook/90_models/google/gemini_3/video_input.py
python cookbook/90_models/google/gemini_3/pdf_input.py
python cookbook/90_models/google/gemini_3/csv_input.py
```

- Replace the landmark path with your photograph. Compare the visible clues with what Google Search found.
- The image example creates an original, then passes its bytes back for an edit. Compare the two printed paths. The speech example prints a WAV path. Both scripts leave new files in the system temporary directory.
- The audio and video examples read local samples from the [test resources](../../../11_knowledge/assets). Try `--youtube URL` with a public video instead of the sample MP4.
- The PDF example sends Google a public recipe URL. The CSV example sends three fictional sales records. Drama should lead by 40 tickets.

## Search, cache and remember

The File Search example creates a remote store and uploads a workshop note. The cache example sends the [Google model entries](../../../99_docs/INDEX.md#google) to a five-minute cache. Both request cleanup in a `finally` block. Check the printed resource name in your account if cleanup fails or you interrupt a run.

```shell
python cookbook/90_models/google/gemini_3/file_search.py
python cookbook/90_models/google/gemini_3/prompt_caching.py
```

Look for the workshop location and the kit collection point. Compare the number of cached tokens across the two questions.

The recipe assistant, tutor, team, workflow and AgentOS server each use a temporary SQLite database. Chroma keeps vectors in memory. A separate run starts fresh.

```shell
python cookbook/90_models/google/gemini_3/recipe_knowledge.py
python cookbook/90_models/google/gemini_3/tutor_memory.py
```

The recipe assistant indexes two notes. Ask when to add the basil without repeating the recipe name. The Spanish tutor switches sessions for the same student. Look for the student's preference for hints in English. The agent decides when to remember a preference or save a reusable teaching technique.

## Coordinate and serve agents

```shell
python cookbook/90_models/google/gemini_3/content_team.py
python cookbook/90_models/google/gemini_3/research_workflow.py
python cookbook/90_models/google/gemini_3/agent_os.py
```

The server imports the agents, team and workflow from the other scripts in this folder. Start it with the last command above. You can run the first two commands independently to see how the team and workflow behave.

The team leader chooses how to involve the writer, editor and fact checker. The workflow runs two research steps in parallel, stops if the analysis is too short and checks reports containing selected words or numbers. Try changing the length threshold in `quality_gate`.

Open [the local configuration](http://127.0.0.1:7777/config) to find eight agents, one team and one workflow. Add `--load-recipes` to include the ninth agent. This option makes paid embedding requests at startup. Add `--trace` to record traces in the temporary database. If LiteLLM is installed, set `LITELLM_LOCAL_MODEL_COST_MAP=True` to use its local price data. Stop with Ctrl+C.

Next, combine these techniques in the [creative projects](use_cases/README.md).
