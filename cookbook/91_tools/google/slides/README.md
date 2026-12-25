# Google Slides

Follow the [Google setup](../README.md#setup) with a test account. The three creators show previews by default. Only the content reader needs OpenAI.
Writes require a flag and a second confirmation at the prompt. Use the same test account for each consent prompt. Created items persist, including a partially populated file if a later step fails. Only share permitted data with OpenAI and set `OPENAI_API_KEY` for model calls, which can incur charges.

| Example | What to try |
| --- | --- |
| [Create a cover slide](basic.py) | Preview the cover locally. Use `--create` and type CREATE to make a new presentation with one title slide. |
| [Summarize a presentation](content_reader.py) | Set `GOOGLE_PRESENTATION_ID` to an accessible test presentation ID. The title, slide IDs and text go to OpenAI. |
| [Place a video and caption](media_slides.py) | Pass `--video-id VIDEO_ID` for a video you own or have permission to use. Add `--create` and type CREATE to put its reference and caption in a new presentation. |
| [Build a review deck](presentation_builder.py) | Review the sample metrics. Add `--create` and type CREATE to build a new five-slide deck with a comparison, table and section header. |

Run from the repository root after setting any variables listed above.

```bash
python cookbook/91_tools/google/slides/basic.py
```
