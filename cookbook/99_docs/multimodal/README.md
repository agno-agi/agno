# Multimodal guide examples

Start at the repository root with a Python environment. Choose one example. Only the job status example works offline. The others use paid APIs. Set the named keys privately in your shell and share only material you have permission to use.

## Inspect a music job

[Check a ModelsLab result](music_job_status.py) without requesting music or downloading a file.

```bash
uv pip install agno
python cookbook/99_docs/multimodal/music_job_status.py
python cookbook/99_docs/multimodal/music_job_status.py --completed
```

The queued sample has an ID and wait estimate. Only the completed sample produces an audio artifact. Its URL is a placeholder. To inspect your own MP3 job response, use `--job result.json`. Keep the file and any printed link private.

## Follow an image request

[Observe tool events](image_events.py) with `OPENAI_API_KEY`. This sends a prompt to OpenAI and requests an image. It prints the tool name and two counts for the same result. No file is saved.

```bash
uv pip install agno openai
python cookbook/99_docs/multimodal/image_events.py
```

For a version that writes a new file, try [saving the image bytes](../../90_models/openai/responses/image_generation_agent.py).

## Review a podcast script

[Draft a narration](blog_to_podcast.py) with `FIRECRAWL_API_KEY` and `OPENAI_API_KEY`. Replace the URL with a public article you can share. Firecrawl receives the URL and OpenAI receives the article text. Both calls happen before review.

```bash
uv pip install agno openai firecrawl-py elevenlabs
python cookbook/99_docs/multimodal/blog_to_podcast.py https://example.com/
```

Press Enter to stop after the preview. To request speech, set `ELEVEN_LABS_API_KEY` before starting and type `y` only after reviewing the script. ElevenLabs receives the exact approved text. The script prints a new temporary MP3 path. Remove the file when finished.

## Find highlights in a video

[Rank candidate clips](video_to_shorts.py) with `GOOGLE_API_KEY`. Replace the path with a local MP4 of at most 10 MB. The script sends the video bytes to Gemini for analysis.

```bash
uv pip install agno google-genai
python cookbook/99_docs/multimodal/video_to_shorts.py ./talk.mp4
```

Review the proposed start and end times against your video. The script prints up to three clips lasting 15–60 seconds and scoring at least 8 out of 10. Try changing the threshold. Editing remains a separate manual step.
